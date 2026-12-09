import hashlib

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools.binary import BinaryBytes

# what a published version keeps as it was published
FROZEN_FIELDS = {'content_type', 'body', 'document_file', 'document_filename', 'policy_id', 'sign_template_id'}


class HrPolicyVersion(models.Model):
    """ The text of a policy at a time: written in the editor or a PDF file. Published, it is asked to every
    employee of the policy; the next version published replaces it and asks everyone again. """
    _name = 'hr.policy.version'
    _description = 'Policy Version'
    _check_company_auto = True
    _order = 'policy_id, number desc'

    policy_id = fields.Many2one('hr.policy', required=True, ondelete='cascade', index=True, check_company=True)
    number = fields.Integer(string='Version', readonly=True, copy=False)
    name = fields.Char(compute='_compute_name')
    content_type = fields.Selection([
        ('text', 'Text'),
        ('pdf', 'PDF File'),
    ], string='Content', required=True, default='text')
    body = fields.Html(string='Text', sanitize_style=True)
    document_file = fields.Binary(string='PDF', attachment=True)
    document_filename = fields.Char()
    change_note = fields.Text(string='What Changed')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('published', 'Published'),
        ('superseded', 'Replaced'),
    ], required=True, default='draft', readonly=True, copy=False, index=True)
    date_published = fields.Datetime(string='Published On', readonly=True, copy=False)
    published_by_id = fields.Many2one('res.users', readonly=True, copy=False)
    document_hash = fields.Char(string='Fingerprint', readonly=True, copy=False,
                                help='SHA-256 of the version as published.')
    answer_type = fields.Selection(related='policy_id.answer_type')
    sign_template_id = fields.Many2one(
        'sign.template', string='Signature Fields', copy=False, check_company=True,
        domain="[('active', '=', True)]",
        help='The Sign template of this version: the fields the employee fills (signature, date, name...) placed '
             'on its pages, and optionally other contacts countersigning. Without it, the employee signs on a page '
             'added at the end.')
    sign_template_hash = fields.Char(readonly=True, copy=False,
                                     help='SHA-256 of the text the template was made from.')
    assignment_ids = fields.One2many('hr.policy.assignment', 'version_id', string='Answers')
    company_id = fields.Many2one(related='policy_id.company_id', store=True, index=True)

    @api.depends('policy_id.name', 'number')
    def _compute_name(self):
        for version in self:
            version.name = self.env._('%(policy)s, version %(number)s', policy=version.policy_id.name,
                                      number=version.number)

    @api.model_create_multi
    def create(self, vals_list):
        versions = super().create(vals_list)
        for version in versions:
            others = version.policy_id.version_ids - version
            version.number = max(others.mapped('number'), default=0) + 1
        return versions

    def write(self, vals):
        if FROZEN_FIELDS & set(vals) and not self.env.su and any(v.state != 'draft' for v in self):
            raise UserError(self.env._('A published version stays as it was published: write a new version instead.'))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_published(self):
        if any(version.state != 'draft' for version in self):
            raise UserError(self.env._('Only a draft version can be deleted.'))

    def _get_pdf(self):
        """ :return: the version as a PDF, to sign """
        self.ensure_one()
        if self.content_type == 'pdf':
            data = self.sudo().document_file
            return data.content if data else b''
        return self.env['ir.actions.report'].sudo()._render_qweb_pdf(
            'om_hr_sign.action_report_policy_version', res_ids=self.ids)[0]

    def _get_content_bytes(self):
        self.ensure_one()
        if self.content_type == 'pdf':
            data = self.sudo().document_file
            return data.content if data else b''
        return (self.body or '').encode()

    # ------------------------------------------------------------------
    # Sign template
    # ------------------------------------------------------------------

    def _sign_template_matches(self):
        """ :return: whether the template is made of the content of the version: the same PDF file, or the
                     text it was made from """
        self.ensure_one()
        template = self.sign_template_id.sudo()
        if not template:
            return False
        if self.content_type == 'pdf':
            return hashlib.sha1(self._get_content_bytes()).hexdigest() == template.document_checksum
        return self.sign_template_hash == hashlib.sha256(self._get_content_bytes()).hexdigest()

    def _sign_template_employee_role(self):
        """ :return: the role of the template the employee signs as: the one chosen when sending """
        self.ensure_one()
        return self.sign_template_id.sudo().role_ids.filtered(lambda role: role.signer_type == 'choose')

    def _check_sign_template(self):
        """ Raise when the template cannot be sent to the employees of the version. """
        self.ensure_one()
        template = self.sign_template_id.sudo()
        if not template or self.answer_type != 'sign':
            return
        if not self._sign_template_matches():
            raise UserError(self.env._(
                'The content of %s changed since its signature fields were placed: place them again.', self.name))
        employee_role = self._sign_template_employee_role()
        if len(employee_role) != 1:
            raise UserError(self.env._(
                'The template of %s needs exactly one role "Chosen When Sending": the employee signs as it.',
                self.name))
        others = template.role_ids - employee_role
        if others.filtered(lambda role: role.signer_type != 'partner'):
            raise UserError(self.env._(
                'The other roles of the template of %s countersign as a given contact.', self.name))
        no_email = others.partner_id.filtered(lambda partner: not partner.email)
        if no_email:
            raise UserError(self.env._('%s has no email address to receive the requests.', no_email[0].display_name))
        if any(role.sequence < employee_role.sequence for role in others):
            raise UserError(self.env._('On the template of %s, the employee signs first.', self.name))
        if not employee_role.field_ids.filtered(lambda field: field.type == 'signature'):
            raise UserError(self.env._('Place the signature of the employee on the template of %s.', self.name))

    def action_edit_sign_template(self):
        """ Open the fields of the version in the Sign editor: a template is made of its content the first time,
        and again once the content changed. """
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(self.env._('The signature fields of a published version stay as they were published.'))
        if not self._sign_template_matches():
            content = self._get_content_bytes()
            if self.content_type == 'pdf' and not content.startswith(b'%PDF'):
                raise UserError(self.env._('Upload the PDF of %s.', self.name))
            if self.content_type == 'text' and not self.body:
                raise UserError(self.env._('Write the text of %s.', self.name))
            template = self.env['sign.template'].create({
                'name': self.name,
                'document_file': BinaryBytes(self._get_pdf()),
                'document_filename': '%s.pdf' % self.name,
                'company_id': self.company_id.id,
                'validity_days': 0,
                'reminder_days': self.policy_id.remind_days,
                'role_ids': [Command.create({'name': self.env._('Employee'), 'signer_type': 'choose'})],
            })
            old = self.sign_template_id
            self.write({'sign_template_id': template.id,
                        'sign_template_hash': hashlib.sha256(content).hexdigest()})
            # the template of the former content, when nothing else uses it
            if old and not old.sudo().request_ids and not self.sudo().search_count(
                    [('sign_template_id', '=', old.id)]):
                old.sudo().unlink()
        return self.sign_template_id.action_open_editor()

    def action_publish(self):
        """ Replace the current version and ask everyone the policy reaches. """
        for version in self:
            if version.state != 'draft':
                raise UserError(self.env._('%s is already published.', version.name))
            content = version._get_content_bytes()
            if version.content_type == 'pdf' and not content.startswith(b'%PDF'):
                raise UserError(self.env._('Upload the PDF of %s.', version.name))
            if version.content_type == 'text' and not version.body:
                raise UserError(self.env._('Write the text of %s.', version.name))
            version._check_sign_template()
            previous = version.policy_id.version_ids.filtered(lambda v: v.state == 'published')
            previous.sudo().write({'state': 'superseded'})
            previous.assignment_ids.filtered(lambda a: a.state == 'pending')._cancel()
            version.sudo().write({
                'state': 'published',
                'date_published': fields.Datetime.now(),
                'published_by_id': self.env.uid,
                'document_hash': hashlib.sha256(content).hexdigest(),
            })
            version._assign(version.policy_id._audience())
            version.policy_id.message_post(
                body=self.env._('%(version)s published: %(count)s employees asked.', version=version.name,
                                count=len(version.assignment_ids)),
                subtype_xmlid='mail.mt_note')
        return True

    def _assign(self, employees):
        """ Ask `employees` this version, unless they were already. """
        self.ensure_one()
        employees -= self.sudo().assignment_ids.employee_id
        if not employees:
            return self.env['hr.policy.assignment']
        today = fields.Date.context_today(self)
        due = fields.Date.add(today, days=self.policy_id.due_days) if self.policy_id.due_days else False
        assignments = self.env['hr.policy.assignment'].sudo().create([{
            'version_id': self.id,
            'employee_id': employee.id,
            'date_due': due,
        } for employee in employees])
        assignments._start()
        return assignments

    def action_open(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
        }
