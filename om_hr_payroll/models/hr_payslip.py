from odoo import SUPERUSER_ID, Command, api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

from .hr_rule_parameter import RuleParameters
from .hr_salary_bracket import SalaryBrackets
import babel
import logging
from datetime import date, datetime, time
from markupsafe import Markup
from dateutil.relativedelta import relativedelta
from pytz import timezone, utc

_logger = logging.getLogger(__name__)


# the worked days line holding the time the employee was due to work, the others being the time off
WORKED_DAYS_CODE = 'WORK100'
# the worked days line holding the time worked, for a contract based on attendances
ATTENDED_CODE = 'ATTENDED'


class YearToDate:
    """ What the employee has already been paid since the beginning of the year, by salary rule.

    The rules read it as ``ytd.GROSS``. It holds the payslips already confirmed, not the one being computed:
    a rule needing the year including this period writes ``ytd.GROSS + categories.GROSS``, which says what it
    does and does not depend on the order the rules are computed in.
    """

    def __init__(self, env, employee_id, date_from, date_to):
        self.env = env
        self.employee_id = employee_id
        self.date_from = date_from
        self.date_to = date_to
        self.totals = {}

    def __getattr__(self, code):
        return self.total(code)

    def total(self, code):
        """ :return: the total of the rule `code` over the payslips of the year already confirmed """
        if code not in self.totals:
            self.env.flush_all()
            self.env.cr.execute("""
                SELECT COALESCE(SUM(CASE WHEN slip.credit_note THEN -line.total ELSE line.total END), 0.0)
                  FROM hr_payslip slip
                  JOIN hr_payslip_line line ON line.slip_id = slip.id
                 WHERE slip.employee_id = %s
                   AND slip.state = 'done'
                   AND slip.date_from >= %s
                   AND slip.date_to <= %s
                   AND line.code = %s
            """, (self.employee_id, self.date_from, self.date_to, code))
            self.totals[code] = self.env.cr.fetchone()[0] or 0.0
        return self.totals[code]

    def capped(self, code, base, ceiling):
        """ :return: the part of `base` still under the yearly `ceiling`, the rule `code` holding the part of the
            year already counted. A contribution stopping at a yearly ceiling has a rule SS_BASE computing
            ``result = ytd.capped('SS_BASE', categories.GROSS, parameters.SS_CEILING)`` and is a rate of it. """
        return max(0.0, min(base, ceiling - self.total(code)))

# what a refund takes from each line of the payslip it refunds: what computing the payslip writes
REFUND_LINE_FIELDS = (
    'salary_rule_id', 'version_id', 'name', 'code', 'category_id', 'sequence', 'appears_on_payslip',
    'condition_select', 'condition_python', 'condition_range', 'condition_range_min', 'condition_range_max',
    'amount_select', 'amount_fix', 'amount_python_compute', 'amount_percentage', 'amount_percentage_base',
    'register_id', 'amount', 'employee_id', 'quantity', 'rate',
)

# what may still be written on a confirmed payslip: the trail of what happened to it
PAYSLIP_CLOSED_WRITABLE = {
    'state', 'paid', 'note', 'move_id', 'date', 'number', 'message_ids', 'message_follower_ids',
    'activity_ids', 'line_ids', 'payslip_run_id', 'email_state',
}


class HrPayslip(models.Model):
    _name = 'hr.payslip'
    _description = 'Pay Slip'
    _check_company_auto = True
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    struct_id = fields.Many2one('hr.payroll.structure', string='Structure',
                                help='Defines the rules that have to be applied to this payslip, accordingly '
                                     'to the version/contract chosen.', tracking=True, check_company=True)
    name = fields.Char(string='Payslip Name')
    number = fields.Char(string='Reference', copy=False, tracking=True)
    employee_id = fields.Many2one('hr.employee', string='Employee', required=True, tracking=True, check_company=True)
    date_from = fields.Date(string='Date From', required=True,
                            default=lambda self: fields.Date.context_today(self).replace(day=1), tracking=True)
    date_to = fields.Date(string='Date To', required=True,
                          default=lambda self: fields.Date.context_today(self) + relativedelta(day=31), tracking=True)

    state = fields.Selection([
        ('draft', 'Draft'),
        ('verify', 'Waiting'),
        ('done', 'Done'),
        ('cancel', 'Rejected'),
    ], string='Status', index=True, readonly=True, copy=False, default='draft',
        help="""* When the payslip is created the status is \'Draft\'
                \n* If the payslip is under verification, the status is \'Waiting\'.
                \n* If the payslip is confirmed then status is set to \'Done\'.
                \n* When user cancel payslip the status is \'Rejected\'.""", tracking=True)

    line_ids = fields.One2many('hr.payslip.line', 'slip_id', string='Payslip Lines')
    company_id = fields.Many2one(
        'res.company', string='Company', copy=False,
        default=lambda self: self.env.company
    )
    worked_days_line_ids = fields.One2many(
        'hr.payslip.worked_days', 'payslip_id',
        string='Payslip Worked Days', copy=True
    )
    input_line_ids = fields.One2many(
        'hr.payslip.input', 'payslip_id',
        string='Payslip Inputs', copy=True
    )
    paid = fields.Boolean(string='Made Payment Order ? ', copy=False, tracking=True)
    email_state = fields.Selection([
        ('not_sent', 'Not Sent'),
        ('to_send', 'To Send'),
        ('sent', 'Sent'),
    ], string='Email', default='not_sent', required=True, copy=False, readonly=True, index=True,
        help='To Send: queued, the payslip is emailed to the employee in the background within a few minutes. '
             'Sent: the payslip was emailed.')
    currency_id = fields.Many2one(related='company_id.currency_id')
    gross_wage = fields.Monetary(string='Gross', compute='_compute_wages', store=True,
                                 help='The total of the Gross lines: what the employee earns before the deductions.')
    net_wage = fields.Monetary(string='Net', compute='_compute_wages', store=True,
                               help='The total of the Net lines: what the employee is paid.')
    note = fields.Text(string='Internal Note')

    version_id = fields.Many2one('hr.version', string='Employment Version/Contract', tracking=True, check_company=True)

    details_by_salary_rule_category = fields.One2many('hr.payslip.line',
                                                      compute='_compute_details_by_salary_rule_category',
                                                      string='Details by Salary Rule Category')
    credit_note = fields.Boolean(string='Credit Note', default=False,
                                 help="Indicates this payslip has a refund of another", tracking=True)
    refunded_id = fields.Many2one('hr.payslip', string='Refunded Payslip', readonly=True, copy=False,
                                  index='btree_not_null', check_company=True,
                                  help="The payslip this refund takes back")
    refund_ids = fields.One2many('hr.payslip', 'refunded_id', string='Refunds', readonly=True)
    refunded = fields.Boolean(compute='_compute_refunded', help="A refund not cancelled takes this payslip back")
    refund_count = fields.Integer(compute='_compute_refunded', string='Refund Count')
    payslip_run_id = fields.Many2one('hr.payslip.run', string='Payslip Batches', copy=False, tracking=True,
                                     check_company=True)
    payslip_count = fields.Integer(compute='_compute_payslip_count', string="Payslip Computation Details")

    @api.depends('line_ids.total', 'line_ids.category_id.code')
    def _compute_wages(self):
        for payslip in self:
            payslip.gross_wage = sum(payslip.line_ids.filtered(
                lambda line: line.category_id.code == 'GROSS').mapped('total'))
            payslip.net_wage = sum(payslip.line_ids.filtered(
                lambda line: line.category_id.code == 'NET').mapped('total'))

    @api.depends('refund_ids.state')
    def _compute_refunded(self):
        for payslip in self:
            payslip.refunded = any(refund.state != 'cancel' for refund in payslip.refund_ids)
            payslip.refund_count = len(payslip.refund_ids)

    def action_open_refunds(self):
        self.ensure_one()
        return {
            'name': _('Refunds'),
            'type': 'ir.actions.act_window',
            'res_model': 'hr.payslip',
            'view_mode': 'list,form',
            'domain': [('refunded_id', '=', self.id)],
            'context': {'create': False},
        }

    def _check_not_refunded(self):
        """ Raise if a payslip is taken back by a refund: the refund goes first. """
        refunded = self.filtered('refunded')
        if refunded:
            raise UserError(_('The payslip %s is refunded: cancel its refund first.',
                              refunded[0].number or refunded[0].name or ''))

    def _compute_details_by_salary_rule_category(self):
        for payslip in self:
            payslip.details_by_salary_rule_category = payslip.mapped('line_ids').filtered(lambda line: line.category_id)

    def _compute_payslip_count(self):
        for payslip in self:
            payslip.payslip_count = len(payslip.line_ids)

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        if any(self.filtered(lambda payslip: payslip.date_from > payslip.date_to)):
            raise ValidationError(_("Payslip 'Date From' must be earlier 'Date To'."))

    def _is_payroll_manager(self):
        return self.env.su or self.env.user.has_group('om_hr_payroll.group_hr_payroll_manager')

    def _check_own_payslip(self):
        """ Payroll officers do not confirm, cancel or reset their own payslips: a payroll manager does. """
        if self.env.su or self.env.user.has_group('om_hr_payroll.group_hr_payroll_manager'):
            return
        own = self.filtered(lambda payslip: payslip.employee_id.user_id == self.env.user)
        if own:
            raise UserError(_('You cannot change the status of your own payslip %s: ask a payroll manager.',
                              ', '.join(own.mapped(lambda payslip: payslip.number or payslip.name or ''))))

    @api.model
    def _om_own_payslip(self, payslip_id):
        """ :return: the confirmed payslip of that id when it belongs to the current user, an internal one,
            else raise """
        payslip = self.sudo().browse(int(payslip_id)).exists()
        if not self.env.user._is_internal() or not payslip or payslip.state != 'done' or payslip.credit_note \
                or payslip.employee_id.user_id != self.env.user:
            raise AccessError(_('This payslip is not yours.'))
        return payslip

    def _om_render_pdf(self):
        """ :return: the PDF of the payslip and its file name, rendered as the super user: the report shows fields
            of the employee only HR reads, e.g. the bank account. Check the payslip is the user's first. """
        self.ensure_one()
        pdf, _type = self.env['ir.actions.report'].sudo()._render_qweb_pdf(
            'om_hr_payroll.action_report_payslip', res_ids=self.ids)
        name = '%s.pdf' % (self.number or self.name or 'payslip').replace('/', '_')
        return pdf, name

    @api.model
    def _om_render_own_statement(self, year):
        """ :return: the PDF of the annual statement of the current user for the payroll year starting in `year`,
            and its file name, rendered as the super user like the payslip """
        employees = self.env['hr.employee'].sudo().search([('user_id', '=', self.env.uid)])
        if not employees or not self.env.user._is_internal():
            raise AccessError(_('Only an employee has an annual statement.'))
        pdf, _type = self.env['ir.actions.report'].sudo()._render_qweb_pdf(
            'om_hr_payroll.action_report_annual_statement', res_ids=employees.ids, data={'year': year})
        return pdf, 'Annual Statement %s.pdf' % year

    def action_om_download_own_statement(self):
        """ The annual statement of the payroll year before, the one the employee declares """
        today = fields.Date.context_today(self)
        year = self._get_year_start(today, self.env.company).year - 1
        return {'type': 'ir.actions.act_url', 'url': '/my/payslip/statement/%s' % year, 'target': 'download'}

    def action_om_download_own(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_url', 'url': '/my/payslip/%s/pdf' % self.id, 'target': 'download'}

    def _check_confirmed_by_manager(self, message):
        """ Raise if the current user, not a payroll manager, changes the status of a confirmed payslip. """
        confirmed = self.filtered(lambda payslip: payslip.state == 'done')
        if confirmed and not self._is_payroll_manager():
            raise UserError(message % ', '.join(
                confirmed.mapped(lambda payslip: payslip.number or payslip.name or '')))

    def _check_set_to_draft(self):
        """ Raise if the payslips cannot be set back to draft by the current user. """
        self._check_own_payslip()
        self._check_not_refunded()
        self._check_confirmed_by_manager(_('Only a payroll manager can set a confirmed payslip back to draft: %s'))

    def _check_cancel(self):
        """ Raise if the payslips cannot be cancelled by the current user: a confirmed payslip was paid, a payroll
            manager takes it back. """
        self._check_own_payslip()
        self._check_not_refunded()
        self._check_confirmed_by_manager(_('Only a payroll manager can cancel a confirmed payslip: %s'))

    def action_payslip_draft(self):
        self._check_set_to_draft()
        return self.write({'state': 'draft'})

    def action_payslip_done(self):
        self._check_own_payslip()
        # a refund confirms the lines it took from the payslip it refunds, as they are; and so does a computed
        # payslip, lines edited by hand included, when the company keeps them
        if not self.env.context.get('hr_payslip_keep_lines'):
            self.filtered(lambda payslip: not (
                payslip.line_ids and payslip.company_id.om_payroll_keep_lines_on_confirm)).compute_sheet()
        res = self.write({'state': 'done'})
        self._send_automatically('confirm')
        return res

    def action_payslip_cancel(self):
        self._check_cancel()
        return self.write({'state': 'cancel'})

    def refund_sheet(self):
        not_refundable = self.filtered(lambda payslip: payslip.state != 'done' or payslip.credit_note)
        if not_refundable:
            raise UserError(_('Only a confirmed payslip can be refunded, not a refund: %s',
                              not_refundable[0].number or not_refundable[0].name or ''))
        self._check_not_refunded()
        refunds = self.env['hr.payslip']
        for payslip in self:
            # the lines the payslip paid, as they are: computed again, the refund would take back what the payslip
            # would pay today, after a raise, a new rate or a time off validated since
            lines = [{
                name: line[name].id if line._fields[name].type == 'many2one' else line[name]
                for name in REFUND_LINE_FIELDS
            } for line in payslip.line_ids]
            copied_payslip = payslip.copy({
                'credit_note': True,
                'refunded_id': payslip.id,
                'name': _('Refund: %s', payslip.name or ''),
                'number': self.env['ir.sequence'].next_by_code('salary.slip'),
                'line_ids': [(0, 0, values) for values in lines],
            })
            copied_payslip.with_context(hr_payslip_keep_lines=True).action_payslip_done()
            refunds |= copied_payslip
        form_view_ref = self.env.ref('om_hr_payroll.view_hr_payslip_form', False)
        list_view_ref = self.env.ref('om_hr_payroll.view_hr_payslip_tree', False)
        return {
            'name': (_("Refund Payslip")),
            'view_mode': 'list,form',
            'res_model': 'hr.payslip',
            'type': 'ir.actions.act_window',
            'target': 'current',
            'domain': [('id', 'in', refunds.ids)],
            'views': [(list_view_ref and list_view_ref.id or False, 'list'),
                      (form_view_ref and form_view_ref.id or False, 'form')],
            'context': {}
        }

    def _queue_email(self):
        """ Queue the payslips to be emailed in the background by the Payroll: Email Payslips scheduled action:
            emailing hundreds of payslips, each with its PDF, at once would not fit in one request. """
        if self:
            self.email_state = 'to_send'
            self.env.ref('om_hr_payroll.ir_cron_send_payslips')._trigger()

    def _send_by_email(self):
        """ Email their payslip to the employees now, with the payslip attached, and mark the payslips sent. The
            emails go to the outgoing mail queue, sent by the mail scheduler. Called by the scheduled action.
            :return: the payslips emailed, and the ones whose employee has no work email """
        template = self.env.ref('om_hr_payroll.mail_template_payslip')
        without_email = self.filtered(lambda payslip: not payslip.employee_id.work_email)
        to_send = self - without_email
        if to_send:
            to_send.with_context(mail_notify_force_send=False).message_post_with_source(
                template, message_type='comment', subtype_xmlid='mail.mt_comment')
            to_send.email_state = 'sent'
        if without_email:
            without_email.email_state = 'not_sent'
        return to_send, without_email

    @api.model
    def _cron_send_payslips(self, batch_size=20):
        """ Email the payslips queued, batch_size at a time. From the scheduled action, the progress is committed
            after each batch: a run stopped by its time limit goes on with the payslips left at the next run. A
            payslip that cannot be emailed, e.g. its PDF fails, is put back to Not Sent and says why. """
        domain = [('email_state', '=', 'to_send')]
        while payslips := self.search(domain, limit=batch_size, order='id'):
            for payslip in payslips:
                try:
                    with self.env.cr.savepoint():
                        without_email = payslip.with_company(payslip.company_id)._send_by_email()[1]
                except (UserError, ValidationError) as error:
                    _logger.exception('The payslip %s could not be emailed', payslip.id)
                    payslip.email_state = 'not_sent'
                    payslip.message_post(body=_('Not emailed: %s', error.args[0]))
                    continue
                if without_email:
                    payslip.message_post(body=_('Not emailed: the employee has no work email.'))
            if self.env.context.get('cron_id') and not self.env['ir.cron']._commit_progress(
                    len(payslips), remaining=self.search_count(domain)):
                break

    def _send_automatically(self, mode):
        """ Queue the confirmed payslips of the companies that email them in this mode ('confirm' or 'paid'):
            once each, and never the refunds. A payslip whose employee has no work email says so in its chatter. """
        payslips = self.filtered(lambda payslip: payslip.state == 'done' and not payslip.credit_note
                                 and payslip.email_state == 'not_sent'
                                 and payslip.company_id.om_payroll_send_mode == mode)
        without_email = payslips.filtered(lambda payslip: not payslip.employee_id.work_email)
        for payslip in without_email:
            payslip.message_post(body=_('Not emailed: the employee has no work email.'))
        (payslips - without_email)._queue_email()
        return payslips

    def action_send_payslips(self):
        """ Queue the confirmed payslips to be emailed to their employees, with the payslip attached, in the
            background: only the confirmed payslips of employees with a work email are queued. """
        payslips = self.filtered(lambda payslip: payslip.state == 'done')
        not_done = self - payslips
        without_email = payslips.filtered(lambda payslip: not payslip.employee_id.work_email)
        to_send = payslips - without_email
        to_send._queue_email()
        message = _('%s payslip(s) queued: they are emailed in the background within a few minutes.',
                    len(to_send))
        if without_email:
            message += ' ' + _('Not sent, the employee has no work email: %s.',
                               ', '.join(without_email.mapped('employee_id.name')))
        if not_done:
            message += ' ' + _('Not sent, the payslip is not confirmed: %s.',
                               ', '.join(not_done.mapped(lambda payslip: payslip.number or payslip.name or '')))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'warning' if without_email or not_done or not to_send else 'success',
                'message': message,
                'sticky': bool(without_email or not_done),
            },
        }

    def action_send_email(self):
        self.ensure_one()
        ir_model_data = self.env['ir.model.data']
        try:
            template_id = self.env.ref('om_hr_payroll.mail_template_payslip').id
        except ValueError:
            template_id = False
        try:
            compose_form_id = ir_model_data._xmlid_lookup('mail.email_compose_message_wizard_form')[1]
        except ValueError:
            compose_form_id = False
        ctx = {
            'default_model': 'hr.payslip',
            'default_res_ids': self.ids,
            'default_use_template': bool(template_id),
            'default_template_id': template_id,
            'default_composition_mode': 'comment',
        }
        return {
            'name': _('Compose Email'),
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'res_model': 'mail.compose.message',
            'views': [(compose_form_id, 'form')],
            'view_id': compose_form_id,
            'target': 'new',
            'context': ctx,
        }

    def check_done(self):
        return True

    def unlink(self):
        if any(self.filtered(lambda payslip: payslip.state not in ('draft', 'cancel'))):
            raise UserError(_('You cannot delete a payslip which is not draft or cancelled!'))
        return super().unlink()

    @api.model
    def get_versions(self, employee, date_from, date_to):
        """
        @param employee: recordset of employee
        @param date_from: date field
        @param date_to: date field
        @return: returns the ids of the versions of the employee in contract during the given dates, the version in
                 effect at the end of the period first. A version amended during the period is replaced by its
                 amendment: a payslip is computed with a single version.
        """
        versions = employee._get_versions_with_contract_overlap_with_period(
            fields.Date.to_date(date_from), fields.Date.to_date(date_to))
        return versions.sorted('date_version', reverse=True).ids

    def write(self, vals):
        # a confirmed or rejected payslip is a document: its amounts, employee and period do not change any more
        if not self._is_payroll_manager() and set(vals) - PAYSLIP_CLOSED_WRITABLE:
            closed = self.filtered(lambda payslip: payslip.state in ('done', 'cancel'))
            if closed:
                raise UserError(_('The payslip %s is confirmed: ask a payroll manager to change it.',
                                  closed[0].number or closed[0].name or ''))
        res = super().write(vals)
        if vals.get('paid'):
            self._send_automatically('paid')
        return res

    def action_refresh_worked_days(self):
        """ Build the worked days of the draft payslips again from the calendar, the time off or the work entries,
            e.g. for a time off validated after the payslip was made. The inputs stay as they are. """
        not_draft = self.filtered(lambda payslip: payslip.state != 'draft')
        if not_draft:
            raise UserError(_('Only the worked days of a draft payslip can be refreshed: %s',
                              not_draft[0].number or not_draft[0].name or ''))
        for payslip in self:
            versions = payslip.version_id or self.env['hr.version'].browse(
                self.get_versions(payslip.employee_id, payslip.date_from, payslip.date_to)[:1])
            if not versions:
                continue
            lines = self.get_worked_day_lines(versions, payslip.date_from, payslip.date_to)
            payslip.worked_days_line_ids = [Command.clear()] + [Command.create(line) for line in lines]
        # the lines computed already follow the new worked days
        self.filtered('line_ids').compute_sheet()
        return True

    def compute_sheet(self):
        closed = self.filtered(lambda payslip: payslip.state in ('done', 'cancel'))
        if closed:
            raise UserError(_('The payslip %s is confirmed: set it back to draft before computing it again.',
                              closed[0].number or closed[0].name or ''))
        for payslip in self:
            number = payslip.number or self.env['ir.sequence'].next_by_code('salary.slip')
            # delete old payslip lines
            payslip.line_ids.unlink()

            version_ids = payslip.version_id.ids or \
                          self.get_versions(payslip.employee_id, payslip.date_from, payslip.date_to)[:1]

            if not version_ids:
                raise ValidationError(
                    _("No running version/contract found for the employee: %s or no version in the given period",
                      payslip.employee_id.name))

            lines = [(0, 0, line) for line in self._get_payslip_lines(version_ids, payslip.id)]
            payslip.write({'line_ids': lines, 'number': number})
        return True

    @api.model
    def _get_tax_year(self, year, company):
        """ :return: the first and last day of the payroll year of the company starting in the calendar `year`,
            e.g. April 2026 to March 2027 for 2026 when the fiscal year starts in April """
        start = self._get_year_start(date(year, 12, 31), company)
        return start, start + relativedelta(years=1, days=-1)

    @api.model
    def _get_year_start(self, date, company):
        """ :return: the day the payroll year of the company starts, for the year containing `date`

        The fiscal year of the company is used, so that the year to date follows what the company already
        declares in Odoo: April to March, July to June or the calendar year. Without accounting installed,
        there is no fiscal year to read and the calendar year is used.
        """
        if hasattr(company, 'compute_fiscalyear_dates'):
            return company.compute_fiscalyear_dates(date)['date_from']
        return date.replace(month=1, day=1)

    @api.model
    def _get_paid_rate(self, work_entry_type):
        """ :return: how much of a time off of this time type is paid: 1.0 in full, 0.0 not at all, 0.5 half

        A time type marked unpaid in the Time Off application is not paid whatever its rate, and a time off
        without a time type is taken as paid, so that nothing is deducted by surprise.
        """
        if not work_entry_type:
            return 1.0
        if 'unpaid' in work_entry_type._fields and work_entry_type.unpaid:
            return 0.0
        return work_entry_type.amount_rate

    def _om_wage_rates(self, version):
        """ :return: the daily and the hourly wage of the version, for the salary rules: the monthly wage divided by
            the days per month of the company, then by the hours per day of the working schedule; the hourly wage
            of an hourly contract. """
        self.ensure_one()
        days = version.company_id.om_payroll_month_days or 30.0
        daily_wage = version.wage / days
        calendar = version.resource_calendar_id or version.employee_id.resource_calendar_id
        if version.wage_type == 'hourly':
            hourly_wage = version.hourly_wage
        else:
            hourly_wage = daily_wage / calendar.hours_per_day if calendar.hours_per_day else 0.0
        return {'daily_wage': daily_wage, 'hourly_wage': hourly_wage}

    def _get_contract_end(self, version):
        """ :return: the last day of the contract of `version` for this payslip, False when it is open-ended """
        self.ensure_one()
        return version.contract_date_end

    def _get_contract_periods(self, version, period_from, period_to):
        """ :return: the periods, merged and in order, the employee of `version` is under contract within the
            given dates: every contract of the period counts, e.g. a contract ending on the 10th and the next one
            starting on the 20th. """
        self.ensure_one()
        versions = version | self.env['hr.version'].browse(
            self.get_versions(version.employee_id, period_from, period_to))
        periods = []
        for contract in versions:
            start = max(period_from, contract.contract_date_start or period_from)
            stop = min(period_to, self._get_contract_end(contract) or period_to)
            if start <= stop:
                periods.append((start, stop))
        merged = []
        for start, stop in sorted(periods):
            if merged and start <= merged[-1][1] + relativedelta(days=1):
                merged[-1] = (merged[-1][0], max(merged[-1][1], stop))
            else:
                merged.append((start, stop))
        return merged

    def _get_prorata(self, version):
        """ :return: the share of the pay period the contracts of the employee of `version` cover, in working days
        of its calendar

        A monthly pay is measured against the calendar month of the payslip, so that a contract ending on the 20th
        pays the days worked out of the month. Other frequencies, and a monthly payslip spanning two months, are
        measured against the period of the payslip. Only the contract dates count: a payslip ending before the end
        of the month pays the whole wage of an employee under contract for all of it. A payslip is computed with
        one version, the one in effect at the end of the period: when the employee changes contracts during the
        period, the days of all their contracts are paid at the wage of that version.
        """
        self.ensure_one()
        calendar = version.resource_calendar_id or version.employee_id.resource_calendar_id
        if not calendar:
            return 1.0
        if version.schedule_pay == 'monthly' and (self.date_from.year, self.date_from.month) == \
                (self.date_to.year, self.date_to.month):
            period_from, period_to = self.date_from + relativedelta(day=1), self.date_from + relativedelta(day=31)
        else:
            period_from, period_to = self.date_from, self.date_to
        periods = self._get_contract_periods(version, period_from, period_to)
        if not periods:
            return 0.0
        if periods == [(period_from, period_to)]:
            return 1.0

        def working_days(date_from, date_to):
            return version.employee_id._get_work_days_data(
                datetime.combine(date_from, time.min), datetime.combine(date_to, time.max),
                calendar=calendar, compute_leaves=False)['days']

        period_days = working_days(period_from, period_to)
        if not period_days:
            return 1.0
        return min(sum(working_days(start, stop) for start, stop in periods) / period_days, 1.0)

    @api.model
    def _om_scheduled_time(self, version, calendar, date_from, date_to):
        """ :return: the days and the hours the working schedule plans in the period, within the contract """
        start = max(date_from, version.contract_date_start or date_from)
        stop = min(date_to, version.contract_date_end or date_to)
        if start > stop:
            return 0.0, 0.0
        data = version.employee_id._get_work_days_data(
            *self._om_worked_days_window(version, start, stop), calendar=calendar, compute_leaves=False)
        return data['days'], data['hours']

    @api.model
    def _om_worked_days_window(self, version, date_from, date_to):
        """ :return: the start and the end of the time the payslip counts, in the timezone of the version: the
            whole days of the period. A shift running past midnight at either end is cut there; a module may move
            the ends, e.g. to keep each shift on the payslip of the day it starts. """
        tz = timezone(version._get_tz())
        return (tz.localize(datetime.combine(date_from, time.min)),
                tz.localize(datetime.combine(date_to, time.max)))

    @api.model
    def _om_work_entries(self, versions, start, stop):
        """ :return: the work entry values of `versions` between two datetimes, as `generate_work_entries` gives
            them for whole days """
        start = start.astimezone(utc).replace(tzinfo=None)
        stop = stop.astimezone(utc).replace(tzinfo=None)
        entries = []
        for company, company_versions in versions.grouped('company_id').items():
            entries += company_versions.with_user(SUPERUSER_ID).with_company(company)._generate_work_entries(
                start, stop)
        return entries

    @api.model
    def _om_worked_days_from_work_entries(self, version, calendar, date_from, date_to):
        """ :return: the worked days lines of the version from its work entries, the way core Odoo computes them:
            the working schedule less the time off, or the validated attendances and the time off for a contract
            based on attendances.

            The lines keep the shape the salary rules know: WORK100 is the time the employee was due to work,
            time off included, each time off has a negative line with its paid rate, and a contract based on
            attendances gets an ATTENDED line with the time worked. Overtime is left out: the overtime rule pays it.
        """
        date_from, date_to = fields.Date.to_date(date_from), fields.Date.to_date(date_to)
        # a payslip is computed with one version, but each version gives the work entries of its own days: take
        # them from every version of the period, e.g. a contract amended in the middle of the month
        versions = version.employee_id._get_versions_with_contract_overlap_with_period(date_from, date_to) or version
        entries = self._om_work_entries(versions, *self._om_worked_days_window(version, date_from, date_to))
        overtime_types = self.env['hr.time.rule'].sudo().with_context(active_test=False).search([]).work_entry_type_id
        out_of_contract = self.env.ref('hr_work_entry.generic_hr_work_entry_type_out_of_contract',
                                       raise_if_not_found=False)
        hours_per_day = calendar.hours_per_day

        def days(hours, dates):
            return hours / hours_per_day if hours_per_day else float(len(dates))

        worked_hours, worked_dates, leaves = 0.0, set(), {}
        for entry in entries:
            entry_type = entry['work_entry_type_id']
            if entry_type == out_of_contract or entry_type in overtime_types:
                continue
            if entry_type.count_as == 'absence':
                leave = leaves.setdefault(entry_type, {'hours': 0.0, 'dates': set()})
                leave['hours'] += entry['duration']
                leave['dates'].add(entry['date'])
            else:
                worked_hours += entry['duration']
                worked_dates.add(entry['date'])

        lines = []
        attendance_based = 'attendance_based' in version._fields and version.sudo().attendance_based
        if attendance_based:
            # the hours not due yet are not missing: a payslip computed during its period counts up to today
            due_until = min(date_to, fields.Date.context_today(self))
            scheduled_days, scheduled_hours = self._om_scheduled_time(version, calendar, date_from, due_until)
        else:
            leave_hours = sum(leave['hours'] for leave in leaves.values())
            leave_dates = set().union(*(leave['dates'] for leave in leaves.values())) if leaves else set()
            scheduled_hours = worked_hours + leave_hours
            scheduled_days = days(scheduled_hours, worked_dates | leave_dates)
        lines.append({
            'name': _("Normal Working Days paid at 100%"),
            'sequence': 1,
            'code': WORKED_DAYS_CODE,
            'number_of_days': scheduled_days,
            'number_of_hours': scheduled_hours,
            'version_id': version.id,
        })
        if attendance_based:
            lines.append({
                'name': _('Attended'),
                'sequence': 2,
                'code': ATTENDED_CODE,
                'number_of_days': days(worked_hours, worked_dates),
                'number_of_hours': worked_hours,
                'version_id': version.id,
            })
        for entry_type, leave in leaves.items():
            lines.append({
                'name': entry_type.name,
                'sequence': 5,
                'code': entry_type.code or 'GLOBAL',
                'number_of_days': -days(leave['hours'], leave['dates']),
                'number_of_hours': -leave['hours'],
                'version_id': version.id,
                'work_entry_type_id': entry_type.id,
                'paid_rate': self._get_paid_rate(entry_type),
            })
        return lines

    @api.model
    def get_worked_day_lines(self, versions, date_from, date_to):
        """
        @param versions: Browse record of hr.version
        @return: returns a list of dict containing the input that should be applied
        """
        res = []
        for version in versions:
            calendar = version.resource_calendar_id or version.employee_id.resource_calendar_id
            if not calendar:
                continue
            if version.company_id.om_payroll_worked_days_source == 'work_entries' and version._get_tz():
                res.extend(self._om_worked_days_from_work_entries(version, calendar, date_from, date_to))
                continue

            day_from, day_to = self._om_worked_days_window(
                version, fields.Date.to_date(date_from), fields.Date.to_date(date_to))

            # compute leave days
            leaves = {}
            tz = timezone(version.employee_id.tz or self.env.company.tz or 'UTC')
            day_leave_intervals = version.employee_id.list_leaves(day_from, day_to, calendar=calendar)
            for day, hours, leave in day_leave_intervals:
                holiday = leave.holiday_id
                work_entry_type = holiday.work_entry_type_id
                current_leave_struct = leaves.setdefault(work_entry_type, {
                    'name': work_entry_type.name or _('Global Leaves'),
                    'sequence': 5,
                    'code': work_entry_type.code or 'GLOBAL',
                    'number_of_days': 0.0,
                    'number_of_hours': 0.0,
                    'version_id': version.id,
                    'work_entry_type_id': work_entry_type.id,
                    # a time off without a time type is taken as paid: nothing is deducted for it
                    'paid_rate': self._get_paid_rate(work_entry_type),
                })
                current_leave_struct['number_of_hours'] -= hours
                work_hours = calendar.get_work_hours_count(
                    tz.localize(datetime.combine(day, time.min)),
                    tz.localize(datetime.combine(day, time.max)),
                    compute_leaves=False,
                )
                if work_hours:
                    current_leave_struct['number_of_days'] -= hours / work_hours

            # compute worked days
            work_data = version.employee_id._get_work_days_data(
                day_from,
                day_to,
                calendar=calendar,
                compute_leaves=False,
            )
            attendances = {
                'name': _("Normal Working Days paid at 100%"),
                'sequence': 1,
                'code': WORKED_DAYS_CODE,
                'number_of_days': work_data['days'],
                'number_of_hours': work_data['hours'],
                'version_id': version.id,
            }

            res.append(attendances)
            res.extend(leaves.values())
        return res

    @api.model
    def get_inputs(self, versions, date_from, date_to):
        res = []

        structure_ids = versions.mapped('struct_id').ids
        if not structure_ids:
            structure_ids = versions.mapped('employee_id.struct_id').ids

        rule_ids = self.env['hr.payroll.structure'].browse(structure_ids).get_all_rules()
        sorted_rule_ids = [id for id, sequence in sorted(rule_ids, key=lambda x: x[1])]
        inputs = self.env['hr.salary.rule'].browse(sorted_rule_ids).mapped('input_ids')

        for version in versions:
            for input in inputs:
                input_data = {
                    'name': input.name,
                    'code': input.code,
                    'version_id': version.id,
                }
                res += [input_data]
        return res

    @api.model
    def _get_payslip_lines(self, version_ids, payslip_id):

        def _sum_salary_rule_category(localdict, category, amount):
            if category.parent_id:
                localdict = _sum_salary_rule_category(localdict, category.parent_id, amount)
            # a total of exactly 0 is a total: `x and x + amount or amount` would replace it with the amount
            totals = localdict['categories'].dict
            totals[category.code] = totals.get(category.code, 0.0) + amount
            return localdict

        class BrowsableObject(object):
            def __init__(self, employee_id, dict, env):
                self.employee_id = employee_id
                self.dict = dict
                self.env = env

            def __getattr__(self, attr):
                return attr in self.dict and self.dict.__getitem__(attr) or 0.0

        class EmptyLine(float):
            """ The worked days or the input of a code the payslip has none of: the number 0, false, and every
            value of it 0. So worked_days.Unpaid.number_of_days is 0 instead of an error, and the rules written
            for a missing code, worked_days.WORK100 and worked_days.WORK100.number_of_days, still get 0. """

            def __new__(cls):
                return super().__new__(cls, 0.0)

            def __getattr__(self, attr):
                return 0.0

        class LinesByCode(BrowsableObject):
            def __getattr__(self, attr):
                return self.dict[attr] if attr in self.dict else EmptyLine()

        class InputLine(LinesByCode):
            """a class that will be used into the python code, mainly for usability purposes"""

            def sum(self, code, from_date, to_date=None):
                if to_date is None:
                    to_date = fields.Date.context_today(self.env['hr.payslip'])
                self.env.flush_all()
                self.env.cr.execute("""
                    SELECT sum(amount) as sum
                    FROM hr_payslip as hp, hr_payslip_input as pi
                    WHERE hp.employee_id = %s AND hp.state = 'done'
                    AND hp.date_from >= %s AND hp.date_to <= %s AND hp.id = pi.payslip_id AND pi.code = %s""",
                                    (self.employee_id, from_date, to_date, code))
                return self.env.cr.fetchone()[0] or 0.0

        class WorkedDays(LinesByCode):
            """a class that will be used into the python code, mainly for usability purposes"""

            def _sum(self, code, from_date, to_date=None):
                if to_date is None:
                    to_date = fields.Date.context_today(self.env['hr.payslip'])
                self.env.flush_all()
                self.env.cr.execute("""
                    SELECT sum(number_of_days) as number_of_days, sum(number_of_hours) as number_of_hours
                    FROM hr_payslip as hp, hr_payslip_worked_days as pi
                    WHERE hp.employee_id = %s AND hp.state = 'done'
                    AND hp.date_from >= %s AND hp.date_to <= %s AND hp.id = pi.payslip_id AND pi.code = %s""",
                                    (self.employee_id, from_date, to_date, code))
                return self.env.cr.fetchone()

            def sum(self, code, from_date, to_date=None):
                res = self._sum(code, from_date, to_date)
                return res and res[0] or 0.0

            def sum_hours(self, code, from_date, to_date=None):
                res = self._sum(code, from_date, to_date)
                return res and res[1] or 0.0

            def scheduled_days(self):
                """ :return: the days the employee was due to work in the period, time off included """
                return sum(line.number_of_days for line in self.dict.values() if line.code == WORKED_DAYS_CODE)

            def unpaid_ratio(self):
                """ :return: the part of the period that the time off is not paid at, as a negative number

                The days of a time off are held negative, so 2 unpaid days out of 22 give -0.0909. Multiply
                it by the wage to get what has to be taken off the payslip.
                """
                scheduled = self.scheduled_days()
                if not scheduled:
                    return 0.0
                unpaid = sum(line.number_of_days * (1.0 - line.paid_rate)
                             for line in self.dict.values() if line.code != WORKED_DAYS_CODE)
                return unpaid / scheduled

            def scheduled_hours(self):
                """ :return: the hours the employee was due to work in the period, time off included """
                return sum(line.number_of_hours for line in self.dict.values() if line.code == WORKED_DAYS_CODE)

            def attended_hours(self):
                """ :return: the hours worked, for a contract based on attendances; 0 otherwise """
                return sum(line.number_of_hours for line in self.dict.values() if line.code == ATTENDED_CODE)

            def _time_off(self):
                return [line for line in self.dict.values() if line.code not in (WORKED_DAYS_CODE, ATTENDED_CODE)]

            def paid_hours(self):
                """ :return: the hours paid: worked, plus the time off at its paid rate. Without attendances, the
                    working schedule less the time off not paid. """
                time_off = self._time_off()
                if ATTENDED_CODE in self.dict:
                    return self.attended_hours() + sum(-line.number_of_hours * line.paid_rate for line in time_off)
                return self.scheduled_hours() - sum(-line.number_of_hours * (1.0 - line.paid_rate) for line in time_off)

            def missing_hours(self):
                """ :return: for a contract based on attendances, the hours due neither worked nor on time off """
                if ATTENDED_CODE not in self.dict:
                    return 0.0
                leave_hours = sum(-line.number_of_hours for line in self._time_off())
                return max(0.0, self.scheduled_hours() - self.attended_hours() - leave_hours)

            def prorata(self):
                """ :return: the share of the pay period the contract covers, 1.0 for a whole period """
                # not getattr: a missing attribute reads as a worked days code, i.e. 0
                return self.__dict__.get('_prorata', 1.0)

        class Payslips(BrowsableObject):
            """a class that will be used into the python code, mainly for usability purposes"""

            def sum(self, code, from_date, to_date=None):
                if to_date is None:
                    to_date = fields.Date.context_today(self.env['hr.payslip'])
                self.env.flush_all()
                self.env.cr.execute("""SELECT sum(case when hp.credit_note then (-pl.total) else (pl.total) end)
                            FROM hr_payslip as hp, hr_payslip_line as pl
                            WHERE hp.employee_id = %s AND hp.state = 'done'
                            AND hp.date_from >= %s AND hp.date_to <= %s AND hp.id = pl.slip_id AND pl.code = %s""",
                                    (self.employee_id, from_date, to_date, code))
                res = self.env.cr.fetchone()
                return res and res[0] or 0.0

        result_dict = {}
        rules_dict = {}
        worked_days_dict = {}
        inputs_dict = {}
        blacklist = []
        payslip = self.env['hr.payslip'].browse(payslip_id)
        for worked_days_line in payslip.worked_days_line_ids:
            worked_days_dict[worked_days_line.code] = worked_days_line
        for input_line in payslip.input_line_ids:
            inputs_dict[input_line.code] = input_line

        categories = BrowsableObject(payslip.employee_id.id, {}, self.env)
        inputs = InputLine(payslip.employee_id.id, inputs_dict, self.env)
        worked_days = WorkedDays(payslip.employee_id.id, worked_days_dict, self.env)
        payslips = Payslips(payslip.employee_id.id, payslip, self.env)
        rules = BrowsableObject(payslip.employee_id.id, rules_dict, self.env)

        # the rates and the scales the rules read, as they stand at the end of the period being paid
        parameters = RuleParameters(self.env, payslip.date_to, payslip.company_id)
        brackets = SalaryBrackets(self.env, payslip.date_to, payslip.company_id)
        ytd = YearToDate(
            self.env, payslip.employee_id.id,
            self._get_year_start(payslip.date_to, payslip.company_id or self.env.company),
            payslip.date_to)

        baselocaldict = {'categories': categories, 'rules': rules, 'payslip': payslips, 'worked_days': worked_days,
                         'inputs': inputs, 'parameters': parameters, 'brackets': brackets, 'ytd': ytd}

        versions = self.env['hr.version'].browse(version_ids)

        if len(versions) == 1 and payslip.struct_id:
            structures = payslip.struct_id
        else:
            structures = versions.mapped('struct_id') or versions.mapped('employee_id.struct_id')
        # parents first, so that a rule of a child structure overrides the rule of the same code of its parent
        structure_ids = list(dict.fromkeys(structures._get_parent_structure().ids))

        rule_ids = self.env['hr.payroll.structure'].browse(structure_ids).get_all_rules()
        sorted_rule_ids = [id for id, sequence in sorted(rule_ids, key=lambda x: x[1])]
        sorted_rules = self.env['hr.salary.rule'].browse(sorted_rule_ids)

        for version in versions:
            employee = version.employee_id

            # salary rules access the version of the employee as `contract`, and the amounts set on it as
            # `components`, e.g. components.HOUSING
            components = BrowsableObject(
                employee.id,
                {line.code: line.amount for line in version.salary_component_ids if line.code},
                self.env)
            localdict = dict(baselocaldict, employee=employee, contract=version, components=components,
                             **payslip._om_wage_rates(version))
            worked_days._prorata = payslip._get_prorata(version)

            for rule in sorted_rules:
                key = rule.code + '-' + str(version.id)
                localdict['result'] = None
                localdict['result_qty'] = 1.0
                localdict['result_rate'] = 100
                # check if the rule can be applied
                if rule._satisfy_condition(localdict) and rule.id not in blacklist:
                    # compute the amount of the rule
                    amount, qty, rate = rule._compute_rule(localdict)
                    # check if there is already a rule computed with that code
                    previous_amount = rule.code in localdict and localdict[rule.code] or 0.0

                    # set/overwrite the amount computed for this rule in the localdict
                    company = version.employee_id.company_id
                    tot_rule = company.currency_id.round(amount * qty * rate / 100.0)
                    rounded = rule._round(tot_rule)
                    if company.currency_id.compare_amounts(rounded, tot_rule):
                        # the total of a line is quantity x amount x rate: hold the rounded total as its amount
                        amount, qty, rate, tot_rule = rounded, 1.0, 100.0, rounded
                    localdict[rule.code] = tot_rule
                    rules_dict[rule.code] = rule

                    # sum the amount for its salary category
                    localdict = _sum_salary_rule_category(localdict, rule.category_id, tot_rule - previous_amount)

                    result_dict[key] = {
                        'salary_rule_id': rule.id,
                        'version_id': version.id,
                        'name': rule.name,
                        'code': rule.code,
                        'category_id': rule.category_id.id,
                        'sequence': rule.sequence,
                        'appears_on_payslip': rule.appears_on_payslip,
                        'condition_select': rule.condition_select,
                        'condition_python': rule.condition_python,
                        'condition_range': rule.condition_range,
                        'condition_range_min': rule.condition_range_min,
                        'condition_range_max': rule.condition_range_max,
                        'amount_select': rule.amount_select,
                        'amount_fix': rule.amount_fix,
                        'amount_python_compute': rule.amount_python_compute,
                        'amount_percentage': rule.amount_percentage,
                        'amount_percentage_base': rule.amount_percentage_base,
                        'register_id': rule.register_id.id,
                        'amount': amount,
                        'employee_id': version.employee_id.id,
                        'quantity': qty,
                        'rate': rate,
                    }
                else:
                    # blacklist this rule and its children
                    blacklist += [id for id, seq in rule._recursive_search_of_rules()]

        return list(result_dict.values())

    def onchange_employee_id(self, date_from, date_to, employee_id=False, contract_id=False):
        # defaults
        res = {
            'value': {
                'line_ids': [],
                # delete old input lines
                'input_line_ids': [(2, x,) for x in self.input_line_ids.ids],
                # delete old worked days lines
                'worked_days_line_ids': [(2, x,) for x in self.worked_days_line_ids.ids],
                'name': '',
                'version_id': False,
                'struct_id': False,
            }
        }
        if (not employee_id) or (not date_from) or (not date_to):
            return res
        ttyme = datetime.combine(fields.Date.from_string(date_from), time.min)
        employee = self.env['hr.employee'].browse(employee_id)
        locale = self.env.context.get('lang') or 'en_US'
        res['value'].update({
            'name': _('Salary Slip of %(employee)s for %(month)s', employee=employee.name, month=str(
                babel.dates.format_date(date=ttyme, format='MMMM-y', locale=locale))),
            'company_id': employee.company_id.id,
        })

        if not self.env.context.get('contract'):
            # fill with the first contract of the employee
            contract_ids = self.get_versions(employee, date_from, date_to)
        else:
            if contract_id:
                # set the list of contract for which the input have to be filled
                contract_ids = [contract_id]
            else:
                # if we don't give the contract, then the input to fill should be for all current contracts
                # of the employee
                contract_ids = self.get_versions(employee, date_from, date_to)

        if not contract_ids:
            return res
        contract = self.env['hr.version'].browse(contract_ids[0])
        res['value'].update({
            'version_id': contract.id
        })
        struct = contract.struct_id
        if not struct:
            return res
        res['value'].update({
            'struct_id': struct.id,
        })
        # computation of the salary input
        contracts = contract
        worked_days_line_ids = self.get_worked_day_lines(contracts, date_from, date_to)
        input_line_ids = self.get_inputs(contracts, date_from, date_to)
        res['value'].update({
            'worked_days_line_ids': worked_days_line_ids,
            'input_line_ids': input_line_ids,
        })
        return res

    @api.onchange('employee_id', 'date_from', 'date_to')
    def onchange_employee(self):
        self.ensure_one()
        if (not self.employee_id) or (not self.date_from) or (not self.date_to):
            return
        employee = self.employee_id
        date_from = self.date_from
        date_to = self.date_to
        version_ids = []

        ttyme = datetime.combine(fields.Date.from_string(date_from), time.min)
        locale = self.env.context.get('lang') or 'en_US'
        self.name = _('Salary Slip of %(employee)s for %(month)s', employee=employee.name, month=str(
            babel.dates.format_date(date=ttyme, format='MMMM-y', locale=locale)))
        self.company_id = employee.company_id

        if not self.env.context.get('version') or not self.version_id:
            version_ids = self.get_versions(employee, date_from, date_to)
            if not version_ids:
                return
            self.version_id = self.env['hr.version'].browse(version_ids[0])
        version_ids = self.version_id.ids

        if self.version_id.struct_id or employee.struct_id:
            self.struct_id = self.version_id.struct_id or employee.struct_id

        # computation of the salary input
        versions = self.env['hr.version'].browse(version_ids)
        if versions:
            worked_days_line_ids = self.get_worked_day_lines(versions, date_from, date_to)
            worked_days_lines = self.worked_days_line_ids.browse([])
            for r in worked_days_line_ids:
                worked_days_lines += worked_days_lines.new(r)
            self.worked_days_line_ids = worked_days_lines

            input_line_ids = self.get_inputs(versions, date_from, date_to)
            input_lines = self.input_line_ids.browse([])
            for r in input_line_ids:
                input_lines += input_lines.new(r)
            self.input_line_ids = input_lines
            return

    @api.onchange('version_id')
    def onchange_version(self):
        if not self.version_id:
            self.struct_id = False
        self.with_context(version=True).onchange_employee()
        return

    def get_salary_line_total(self, code):
        self.ensure_one()
        line = self.line_ids.filtered(lambda line: line.code == code)
        if line:
            return line[0].total
        else:
            return 0.0


class HrPayslipLine(models.Model):
    _name = 'hr.payslip.line'
    _inherit = 'hr.salary.rule'
    _description = 'Payslip Line'
    _order = 'version_id, sequence'

    slip_id = fields.Many2one('hr.payslip', string='Pay Slip', required=True, ondelete='cascade', check_company=True)
    # the company of the payslip, not the one of the user computing it, nor the one of the rule
    company_id = fields.Many2one(related='slip_id.company_id', store=True, index=True, default=None)
    salary_rule_id = fields.Many2one('hr.salary.rule', string='Rule', required=True, check_company=True)
    employee_id = fields.Many2one('hr.employee', string='Employee', required=True, check_company=True)
    version_id = fields.Many2one('hr.version', string='Version/Contract', required=True, index=True, check_company=True)
    rate = fields.Float(string='Rate (%)', default=100.0)
    amount = fields.Float()
    quantity = fields.Float(default=1.0)
    # stored: the totals of the payslips already paid are summed in SQL, by the year to date and by
    # payslip.sum() in the salary rules
    total = fields.Float(compute='_compute_total', string='Total', store=True)

    @api.depends('quantity', 'amount', 'rate')
    def _compute_total(self):
        for line in self:
            line.total = float(line.quantity) * line.amount * line.rate / 100

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if 'employee_id' not in values or 'version_id' not in values:
                payslip = self.env['hr.payslip'].browse(values.get('slip_id'))
                values['employee_id'] = values.get('employee_id') or payslip.employee_id.id
                values['version_id'] = values.get('version_id') or payslip.version_id.id
        # the lines copy the salary rules, chatter included: they keep no followers, messages nor tracking
        lines = super(HrPayslipLine, self.with_context(tracking_disable=True)).create(vals_list)
        lines._check_payslip_open()
        return lines.with_env(self.env)

    def write(self, vals):
        self._check_payslip_open()
        return super(HrPayslipLine, self.with_context(tracking_disable=True)).write(vals)

    def _track_get_fields(self):
        return set()

    def unlink(self):
        self._check_payslip_open()
        return super().unlink()

    def _check_payslip_open(self):
        """ The lines of a confirmed payslip are what was paid: only a payroll manager changes them. """
        if self.env['hr.payslip']._is_payroll_manager():
            return
        closed = self.slip_id.filtered(lambda payslip: payslip.state in ('done', 'cancel'))
        if closed:
            raise UserError(_('The payslip %s is confirmed: its lines cannot be changed.',
                              closed[0].number or closed[0].name or ''))


class HrPayslipWorkedDays(models.Model):
    _name = 'hr.payslip.worked_days'
    _description = 'Payslip Worked Days'
    _order = 'payslip_id, sequence'

    name = fields.Char(string='Description', required=True)
    payslip_id = fields.Many2one('hr.payslip', string='Pay Slip', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(required=True, index=True, default=10)
    code = fields.Char(required=True, help="The code that can be used in the salary rules")
    number_of_days = fields.Float(string='Number of Days')
    number_of_hours = fields.Float(string='Number of Hours')
    version_id = fields.Many2one('hr.version', string='Version/Contract', required=True,
                                 help="The version for which applied this input")
    work_entry_type_id = fields.Many2one('hr.work.entry.type', string='Time Type')
    paid_rate = fields.Float(
        string='Paid Rate', default=1.0,
        help='The part of the days that is paid, from the time type of the time off: 1 for a time off paid '
             'in full, 0 for an unpaid one, 0.5 for a time off paid at half.')


class HrPayslipInput(models.Model):
    _name = 'hr.payslip.input'
    _description = 'Payslip Input'
    _order = 'payslip_id, sequence'

    name = fields.Char(string='Description', required=True)
    payslip_id = fields.Many2one('hr.payslip', string='Pay Slip', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(required=True, index=True, default=10)
    code = fields.Char(required=True, help="The code that can be used in the salary rules")
    amount = fields.Float(help="Amount used in computation")
    version_id = fields.Many2one('hr.version', string='Version/Contract', required=True,
                                 help="The version for which applied this input")


class HrPayslipRun(models.Model):
    _name = 'hr.payslip.run'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _description = 'Payslip Batches'
    _check_company_auto = True

    name = fields.Char(required=True, tracking=True)
    slip_ids = fields.One2many('hr.payslip', 'payslip_run_id', string='Payslips')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('done', 'Done'),
        ('close', 'Close'),
    ], string='Status', index=True, readonly=True, copy=False, default='draft', tracking=True)
    date_start = fields.Date(
        string='Date From', required=True,
        default=lambda self: fields.Date.context_today(self).replace(day=1),
        tracking=True
    )
    date_end = fields.Date(
        string='Date To', required=True,
        default=lambda self: fields.Date.context_today(self) + relativedelta(day=31),
        tracking=True
    )
    credit_note = fields.Boolean(string='Credit Note', default=False,
                                 help="If its checked, indicates that all payslips generated from here are refund "
                                      "payslips.", tracking=True)
    company_id = fields.Many2one('res.company', string='Company', required=True, default=lambda self: self.env.company)
    om_monthly = fields.Boolean(string='Monthly Batch', readonly=True, copy=False,
                                help='Created by the monthly batch of the company.')
    currency_id = fields.Many2one(related='company_id.currency_id')
    gross_total = fields.Monetary(string='Gross', compute='_compute_totals', store=True,
                                  help='The gross pay of the payslips of the batch that are not rejected; a refund '
                                       'takes its amount off.')
    net_total = fields.Monetary(string='Net', compute='_compute_totals', store=True,
                                help='The net pay of the payslips of the batch that are not rejected; a refund takes '
                                     'its amount off.')

    @api.depends('slip_ids.gross_wage', 'slip_ids.net_wage', 'slip_ids.state', 'slip_ids.credit_note')
    def _compute_totals(self):
        for run in self:
            payslips = run.slip_ids.filtered(lambda payslip: payslip.state != 'cancel')
            run.gross_total = sum(-slip.gross_wage if slip.credit_note else slip.gross_wage for slip in payslips)
            run.net_total = sum(-slip.net_wage if slip.credit_note else slip.net_wage for slip in payslips)

    def _generate_payslips(self, employees, skip_errors=False):
        """ A payslip of the period of the batch for each of the employees, computed. With skip_errors, an
            employee whose payslip cannot be computed is left out: returns the payslips and {employee: error}. """
        self.ensure_one()
        payslips = self.env['hr.payslip']
        errors = {}
        for employee in employees:
            slip_data = payslips.onchange_employee_id(self.date_start, self.date_end, employee.id, contract_id=False)
            values = {
                'employee_id': employee.id,
                'name': slip_data['value'].get('name'),
                'struct_id': slip_data['value'].get('struct_id'),
                'version_id': slip_data['value'].get('version_id'),
                'payslip_run_id': self.id,
                'input_line_ids': [(0, 0, x) for x in slip_data['value'].get('input_line_ids')],
                'worked_days_line_ids': [(0, 0, x) for x in slip_data['value'].get('worked_days_line_ids')],
                'date_from': self.date_start,
                'date_to': self.date_end,
                'credit_note': self.credit_note,
                'company_id': employee.company_id.id,
            }
            if not skip_errors:
                payslips += payslips.create(values)
                continue
            try:
                with self.env.cr.savepoint():
                    payslip = payslips.create(values)
                    payslip.compute_sheet()
                payslips += payslip
            except (UserError, ValidationError) as error:
                errors[employee] = error.args[0]
        if not skip_errors:
            payslips.compute_sheet()
        return payslips, errors

    @api.model
    def _cron_monthly_batch(self):
        """ The batch of the month of the companies with the monthly batch on, from their day of the month. """
        for company in self.env['res.company'].search([('om_payroll_monthly_batch', '=', True)]):
            try:
                with self.env.cr.savepoint():
                    self.with_company(company)._create_monthly_batch(company)
            except (UserError, ValidationError):
                # e.g. no salary journal: the other companies get their batch, this one is tried again tomorrow
                _logger.exception('The monthly batch of %s could not be created', company.name)

    @api.model
    def _create_monthly_batch(self, company, today=None):
        """ The batch of the month of the company with the payslips of its employees under contract, in draft
            to check and confirm; once a month, from the day set on the company. Returns the batch created. """
        today = today or fields.Date.context_today(self)
        date_start = today.replace(day=1)
        date_end = date_start + relativedelta(day=31)
        if today.day < min(company.om_payroll_monthly_batch_day, date_end.day):
            return self
        if self.search_count([('company_id', '=', company.id), ('om_monthly', '=', True),
                              ('date_start', '=', date_start)]):
            return self
        payslip = self.env['hr.payslip']
        employees = self.env['hr.employee']
        without_structure = self.env['hr.employee']
        for employee in self.env['hr.employee'].search([('company_id', '=', company.id)]):
            version_ids = payslip.get_versions(employee, date_start, date_end)
            if not version_ids:
                continue
            if self.env['hr.version'].browse(version_ids[0]).struct_id:
                employees |= employee
            else:
                without_structure |= employee
        locale = self.env.context.get('lang') or 'en_US'
        run = self.create({
            'name': _('Payslips of %s', babel.dates.format_date(date=date_start, format='MMMM y', locale=locale)),
            'date_start': date_start,
            'date_end': date_end,
            'company_id': company.id,
            'om_monthly': True,
        })
        payslips, errors = run._generate_payslips(employees, skip_errors=True)
        body = Markup('<p>%s</p>') % _('Created by the monthly batch: %s payslips in draft, to check and confirm.',
                                         len(payslips))
        if without_structure:
            body += Markup('<p>%s</p>') % _('Left out, their contract has no salary structure: %s',
                                             ', '.join(without_structure.mapped('name')))
        if errors:
            body += Markup('<p>%s</p><ul>%s</ul>') % (
                _('Left out, their payslip could not be computed:'),
                Markup().join(Markup('<li>%s: %s</li>') % (employee.name, error) for employee, error in errors.items()))
        run.message_post(body=body)
        return run

    def draft_payslip_run(self):
        return self.write({'state': 'draft'})

    def close_payslip_run(self):
        return self.write({'state': 'close'})

    def action_send_payslips(self):
        """ Email their confirmed payslip to the employees of the batch, with the payslip attached. """
        self.ensure_one()
        return self.slip_ids.filtered(lambda payslip: payslip.state == 'done').action_send_payslips()

    def action_open_payroll_analysis(self):
        """ The amounts of the payslips of the batch, by employee and by category of rule. """
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('om_hr_payroll.action_hr_payslip_analysis')
        action['display_name'] = _('Payroll Analysis: %s', self.name)
        action['domain'] = [('payslip_run_id', '=', self.id)]
        action['context'] = {
            'search_default_not_cancelled': 1,
            'pivot_row_groupby': ['employee_id'],
            'pivot_column_groupby': ['category_id'],
            'graph_groupbys': ['employee_id', 'category_id'],
        }
        return action

    def action_done_payslip_run(self):
        """ Mark as Done: the payslips changing much from the last confirmed payslip of their employee are
        listed first, to confirm anyway or to check them. The code confirming a batch calls done_payslip_run. """
        self.ensure_one()
        check = self.env['hr.payslip.run.variance']._create_for(self)
        if check:
            return check._get_action()
        return self.done_payslip_run()

    def action_refresh_worked_days(self):
        """ Refresh the worked days of the draft payslips of the batch. """
        self.slip_ids.filtered(lambda payslip: payslip.state == 'draft').action_refresh_worked_days()
        return True

    def done_payslip_run(self):
        # the payslips already confirmed or rejected keep their status and their amounts
        self.slip_ids.filtered(lambda payslip: payslip.state in ('draft', 'verify')).action_payslip_done()
        return self.write({'state': 'done'})

    def unlink(self):
        if any(self.filtered(lambda payslip_run: payslip_run.state not in ('draft'))):
            raise UserError(_('You cannot delete a payslip batch which is not draft!'))
        return super().unlink()
