from odoo import fields, models

CODES_HELP = 'Codes of salary rules or of salary rule categories, separated by commas: their lines are added up.'


class FileLayout(models.Model):
    _inherit = 'file.layout'

    header_titles = fields.Boolean(
        help='Start the header with a row of the titles of its columns, e.g. for the Qatar SIF.')
    wps_format = fields.Selection(
        [('qa', 'Qatar SIF'), ('ae', 'UAE SIF')], string='WPS Format',
        help='A salary file of the Wage Protection System: one line per payslip paid into one account, the '
             'salary split as the format asks, and the checks of the format before the file is sent.')
    wps_basic_codes = fields.Char(string='Basic Salary', default='BASIC,HOURLY', help=CODES_HELP)
    wps_extra_codes = fields.Char(
        string='Extra Income', default='ALW',
        help='%s Qatar: what is paid on top of the basic salary. The deductions are what takes the basic salary '
             'and the extra income down to the net salary.' % CODES_HELP)
    wps_variable_codes = fields.Char(
        string='Variable Pay', default='OVERTIME,BONUS,RETRO',
        help='%s UAE: the variable part of the salary. The fixed part is the rest of the net salary.' % CODES_HELP)
    wps_housing_codes = fields.Char(string='Housing Allowance', default='HOUSING', help=CODES_HELP)
    wps_food_codes = fields.Char(string='Food Allowance', default='MEAL', help=CODES_HELP)
    wps_transport_codes = fields.Char(string='Transport Allowance', default='TRANSPORT', help=CODES_HELP)
    wps_overtime_codes = fields.Char(string='Overtime Allowance', default='OVERTIME', help=CODES_HELP)
    wps_medical_codes = fields.Char(string='Medical Allowance', default='MEDICAL', help=CODES_HELP)
    wps_passage_codes = fields.Char(string='Annual Passage Allowance', default='PASSAGE', help=CODES_HELP)
    wps_encashment_codes = fields.Char(string='Leave Encashment', default='ENCASHMENT', help=CODES_HELP)
    wps_deduction_reason = fields.Selection(
        [('01', '01 - Working hours'), ('02', '02 - Work arrangements'), ('03', '03 - Harm or damage'),
         ('04', '04 - Advance payment'), ('99', '99 - Other reasons')],
        string='Deduction Reason', default='99',
        help='Qatar: the reason code given with the deductions. With 99, the notes list the deduction lines.')
    wps_evp = fields.Boolean(
        string='Variable Pay Records', default=True,
        help='UAE: an EVP record after the EDR record of each employee paid a variable part, with its split.')

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def _wps_now(self):
        now = self.env.context.get('file_layout_now') or fields.Datetime.now()
        return fields.Datetime.context_timestamp(self, now)

    def _base_context(self, records, lines):
        context = super()._base_context(records, lines)
        if self.wps_format:
            now = self._wps_now()
            context.update(now=now, today=now.date(), wps_file=self._wps_file_values(records, lines))
        return context

    def _wps_file_values(self, records, lines):
        """ :return: the values of the employer record of a WPS file: who pays, from which account, for which
            month, and the totals of the employee records """
        self.ensure_one()
        company = lines[0]['company'] if lines else (records.company_id[:1] or self.env.company)
        employer_id = self._wps_employer_id(company)
        account = company._wps_bank_account()
        records_paid = [line for line in lines if line.get('record_type', 'EDR') == 'EDR']
        return {
            'employer_id': employer_id,
            'payer_id': '' if company.wps_payer_qid else employer_id,
            'payer_qid': company.wps_payer_qid or '',
            'bank_code': (account.clearing_number or '').strip(),
            'iban': account.sanitized_account_number or '',
            'period': records_paid[0]['period_to'] if records_paid else self._wps_now().date(),
            'count': len(records_paid),
            'total': sum(line['amount'] for line in records_paid),
        }

    def _wps_employer_id(self, company):
        employer_id = (company.wps_employer_id or '').strip()
        if self.wps_format == 'ae' and employer_id.isdigit():
            # the employer ID of the UAE files is padded with zeros to 13 digits
            employer_id = employer_id.zfill(13)
        return employer_id

    def _get_file_name(self):
        """ The WPS files are named after the employer, its bank and the moment the file was made, e.g.
            SIF_{employer_id}_{bank_code}_{date}_{time} (Qatar) or {employer_id}{stamp} (UAE). """
        if not self.wps_format:
            return super()._get_file_name()
        self.ensure_one()
        now = self._wps_now()
        company = self.env.company
        account = company._wps_bank_account()
        name = (self.file_name or '{layout}').format(
            layout=self.name or '', date=now.strftime('%Y%m%d'), datetime=now.strftime('%Y%m%d_%H%M'),
            company=company.name or '', employer_id=self._wps_employer_id(company),
            bank_code=(account.clearing_number or '').strip(), time=now.strftime('%H%M'),
            stamp=now.strftime('%y%m%d%H%M%S'))
        extension = self.extension or {'csv': 'csv', 'fixed': 'txt', 'xlsx': 'xlsx'}[self.file_format]
        return '%s.%s' % (name.replace('/', '_'), extension.lstrip('.'))

    def _header_title_row(self, row):
        return [(column, column.name, column.name) for column, _value, _text in row]

    def _is_header_row(self, row):
        return bool(row) and row[0][0].section == 'header'

    def _row_text(self, row):
        text = super()._row_text(row)
        if self.header_titles and self._is_header_row(row):
            return '%s\n%s' % (super()._row_text(self._header_title_row(row)), text)
        return text

    def _write(self, rows):
        if self.header_titles and rows and self._is_header_row(rows[0]):
            rows = [self._header_title_row(rows[0]), *rows]
        return super()._write(rows)
