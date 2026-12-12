import re

from odoo import models

WORKED_DAYS_CODES = ('WORK100', 'ATTENDED')
CURRENCIES = {'qa': 'QAR', 'ae': 'AED'}


def _codes(text):
    return {code.strip() for code in (text or '').split(',') if code.strip()}


def _compact(text):
    return re.sub(r'[\s-]', '', text or '')


class HrPayslip(models.Model):
    _inherit = 'hr.payslip'

    def _file_lines(self, layout):
        """ The lines of a WPS file: one per confirmed payslip, the whole net salary paid into one account, with
            the salary split as the format asks; a UAE file adds the record of the variable pay after it. """
        if not layout.wps_format:
            return super()._file_lines(layout)
        payslips = self.filtered(lambda slip: slip.state == 'done' and not slip.credit_note).sorted(
            lambda slip: (slip.employee_id.name or '', slip.id))
        lines = []
        problems = payslips._wps_file_problems(layout)
        for payslip in payslips:
            line = payslip._wps_line(layout)
            line['problems'] = problems + line['problems']
            problems = []
            lines.append(line)
            if layout.wps_format == 'ae' and layout.wps_evp and line['wps']['variable']:
                lines.append(dict(line, record_type='EVP', amount=0.0, problems=[]))
        return lines

    def _wps_line(self, layout):
        self.ensure_one()
        employee = self.employee_id.sudo()
        net = self._net()
        problems = []
        if self.file_export_ids:
            problems.append(self.env._('%(employee)s: the payslip %(payslip)s is already in %(file)s.',
                                       employee=employee.name, payslip=self.number,
                                       file=', '.join(self.file_export_ids.mapped('name'))))
        bank = self._wps_bank(net, problems)
        values = self._wps_values(layout, net)
        values.update(self._wps_employee_values(layout, bank))
        problems.extend(self._wps_problems(layout, values, bank, net))
        return {
            'record': self,
            'object': self,
            'payslip': self,
            'employee': employee,
            'partner': employee.work_contact_id,
            'bank': bank,
            'amount': net,
            'net': net,
            'batch': self.payslip_run_id,
            'company': self.company_id,
            'currency': self.company_id.currency_id,
            'period_from': self.date_from,
            'period_to': self.date_to,
            'line': self._line_total,
            'record_type': 'EDR',
            'wps': values,
            'problems': problems,
        }

    def _wps_bank(self, net, problems):
        """ :return: the account the whole salary is paid into: WPS pays each employee into one account """
        employee = self.employee_id.sudo()
        transfers = self._bank_split(net) if net > 0 else []
        bank = transfers[0][0] if transfers else employee.primary_bank_account_id
        if len(transfers) > 1:
            problems.append(self.env._(
                '%(employee)s: the salary distribution splits the salary over %(count)s accounts, a WPS file pays '
                'it into one: %(account)s.', employee=employee.name, count=len(transfers),
                account=bank.account_number))
        if not bank:
            problems.append(self.env._('%s has no bank account.', employee.name))
        elif not bank.allow_out_payment:
            problems.append(self.env._('%(employee)s: the account %(account)s is not trusted for payments.',
                                       employee=employee.name, account=bank.account_number))
        return bank

    def _wps_total(self, codes):
        codes = _codes(codes)
        return sum(line.total for line in self.line_ids if line.code in codes or line.category_id.code in codes)

    def _wps_allowance(self, codes):
        """ :return: the total of the lines of the codes; without such lines, e.g. when one Allowances rule pays
            every salary component of the contract, the amount of the components of these codes """
        codes_set = _codes(codes)
        lines = self.line_ids.filtered(lambda line: line.code in codes_set or line.category_id.code in codes_set)
        if lines:
            return sum(lines.mapped('total'))
        components = self.version_id.sudo().salary_component_ids.filtered(lambda line: line.code in codes_set)
        return sum(components.mapped('amount'))

    def _wps_days(self):
        """ :return: the days of the pay period: calendar days, days worked, days of time off and of unpaid
            time off. The days of time off are negative on the worked days of the payslip. """
        worked_days = self.worked_days_line_ids
        scheduled = worked_days.filtered(lambda line: line.code == 'WORK100')
        attended = worked_days.filtered(lambda line: line.code == 'ATTENDED')
        time_off = worked_days.filtered(lambda line: line.code not in WORKED_DAYS_CODES)
        leave_days = sum(-line.number_of_days for line in time_off)
        unpaid_days = sum(-line.number_of_days * (1.0 - line.paid_rate) for line in time_off)
        if attended:
            worked = sum(attended.mapped('number_of_days'))
        else:
            worked = sum(scheduled.mapped('number_of_days')) - leave_days
        return {
            'calendar_days': (self.date_to - self.date_from).days + 1,
            'worked_days': max(round(worked), 0),
            'leave_days': round(leave_days, 2),
            'unpaid_days': max(round(unpaid_days), 0),
        }

    def _wps_values(self, layout, net):
        """ :return: the salary of the payslip, split as the WPS formats ask, from the codes of the layout """
        currency = self.company_id.currency_id
        basic = currency.round(self._wps_total(layout.wps_basic_codes))
        extra = currency.round(self._wps_total(layout.wps_extra_codes))
        # Qatar: net = basic + extra income - deductions
        deductions = currency.round(basic + extra - net)
        if currency.compare_amounts(deductions, 0) < 0:
            extra, deductions = currency.round(extra - deductions), 0.0
        # UAE: net = fixed + variable, the variable pay split in the EVP record
        variable_codes = _codes(layout.wps_variable_codes)
        variable_lines = self.line_ids.filtered(
            lambda line: line.code in variable_codes or line.category_id.code in variable_codes)
        variable = max(currency.round(sum(variable_lines.mapped('total'))), 0.0)
        values = dict(self._wps_days(), basic=basic, extra=extra, deductions=deductions, variable=variable,
                      fixed=currency.round(net - variable))
        values.update({
            'housing': currency.round(self._wps_allowance(layout.wps_housing_codes)),
            'food': currency.round(self._wps_allowance(layout.wps_food_codes)),
            'transport': currency.round(self._wps_allowance(layout.wps_transport_codes)),
            'overtime': currency.round(self._wps_allowance(layout.wps_overtime_codes)),
            'overtime_hours': round(self.overtime_hours, 2) if 'overtime_hours' in self._fields else 0.0,
            'deduction_reason': (layout.wps_deduction_reason or '') if deductions else '',
            'notes': ', '.join(self.line_ids.filtered(lambda line: line.total < 0).mapped('name'))
            if deductions else '',
            'evp': self._wps_variable_split(layout, variable_lines, variable),
        })
        return values

    def _wps_variable_split(self, layout, variable_lines, variable):
        """ :return: the EVP record of the UAE files: the variable pay split in housing, conveyance, medical,
            annual passage, overtime, other allowances and leave encashment, as text with 2 decimals """
        currency = self.company_id.currency_id
        parts = [_codes(layout.wps_housing_codes), _codes(layout.wps_transport_codes),
                 _codes(layout.wps_medical_codes), _codes(layout.wps_passage_codes),
                 _codes(layout.wps_overtime_codes), None, _codes(layout.wps_encashment_codes)]
        amounts = [0.0] * len(parts)
        for line in variable_lines:
            index = next((index for index, codes in enumerate(parts)
                          if codes and (line.code in codes or line.category_id.code in codes)), 5)
            amounts[index] += line.total
        amounts = [currency.round(amount) for amount in amounts]
        # the other allowances take what is left, so that the split adds up to the variable pay
        amounts[5] = currency.round(variable - sum(amounts[:5]) - amounts[6])
        return ['%.2f' % amount for amount in amounts]

    def _wps_employee_values(self, layout, bank):
        employee = self.employee_id.sudo()
        qid = _compact(employee.identification_id)
        person_id = _compact(employee.wps_person_id)
        if person_id.isdigit() and len(person_id) < 14:
            # the person ID of the UAE files is padded with zeros to 14 digits
            person_id = person_id.zfill(14)
        return {
            'name': employee.legal_name or employee.name or '',
            'qid': qid,
            'visa_id': '' if qid else _compact(employee.visa_no),
            'person_id': person_id,
            'bank_code': (bank.clearing_number or '').strip() if bank else '',
            'account': (bank.sanitized_account_number or '') if bank else '',
        }

    def _wps_problems(self, layout, values, bank, net):
        """ :return: what the bank would reject in the record of the payslip """
        name = self.employee_id.name
        problems = []
        if self.company_id.currency_id.compare_amounts(net, 0) < 0:
            problems.append(self.env._('%(employee)s: the net salary is negative (%(net)s).', employee=name, net=net))
        if (self.date_from.year, self.date_from.month) != (self.date_to.year, self.date_to.month):
            problems.append(self.env._('%(employee)s: the pay period of %(payslip)s is not within one month.',
                                       employee=name, payslip=self.number))
        if bank and not values['bank_code']:
            problems.append(self.env._(
                '%(employee)s: the account %(account)s has no clearing number, the WPS code of its bank.',
                employee=name, account=bank.account_number))
        checks = self._wps_problems_qa if layout.wps_format == 'qa' else self._wps_problems_ae
        problems.extend(checks(values, bank))
        return problems

    def _wps_problems_qa(self, values, bank):
        name = self.employee_id.name
        problems = []
        if not values['qid'] and not values['visa_id']:
            problems.append(self.env._('%s has neither a QID (Identification No) nor a visa number.', name))
        elif values['qid'] and not (values['qid'].isdigit() and len(values['qid']) == 11):
            problems.append(self.env._('%(employee)s: the QID %(qid)s is not 11 digits.', employee=name,
                                       qid=values['qid']))
        if len(values['name'].split()) < 2:
            problems.append(self.env._('%s: the name needs at least two parts, as on the QID.', name))
        account = values['account']
        payer_code = (self.company_id._wps_bank_account().clearing_number or '').strip()
        if bank and account.startswith('QA') and len(account) != 29:
            problems.append(self.env._('%(employee)s: the IBAN %(iban)s is not 29 characters.', employee=name,
                                       iban=account))
        elif bank and not account.startswith('QA') and values['bank_code'] != payer_code:
            problems.append(self.env._('%(employee)s: an account in another bank than the payer is given by its '
                                       'IBAN, not %(account)s.', employee=name, account=account))
        return problems

    def _wps_problems_ae(self, values, bank):
        name = self.employee_id.name
        problems = []
        person_id = values['person_id']
        if not person_id:
            problems.append(self.env._('%s has no WPS Person ID.', name))
        elif not (person_id.isalnum() and 14 <= len(person_id) <= 35):
            problems.append(self.env._('%(employee)s: the WPS Person ID %(person)s is not 14 digits.',
                                       employee=name, person=person_id))
        if bank and not (values['account'].startswith('AE') and len(values['account']) == 23):
            problems.append(self.env._('%(employee)s: the account %(account)s is not a UAE IBAN of 23 characters.',
                                       employee=name, account=values['account']))
        if values['bank_code'] and not (values['bank_code'].isdigit() and len(values['bank_code']) == 9):
            problems.append(self.env._('%(employee)s: the routing code %(code)s is not 9 digits.', employee=name,
                                       code=values['bank_code']))
        if self.company_id.currency_id.compare_amounts(values['fixed'], 0) < 0:
            problems.append(self.env._('%(employee)s: the variable pay is more than the net salary, the fixed part '
                                       'would be negative.', employee=name))
        return problems

    def _wps_file_problems(self, layout):
        """ :return: what the bank would reject in the employer record of the file """
        if not self:
            return []
        problems = []
        if len(self.company_id) > 1:
            problems.append(self.env._('A WPS file is for one employer: export the payslips of each company apart.'))
        months = {(slip.date_to.year, slip.date_to.month) for slip in self}
        if len(months) > 1:
            problems.append(self.env._('A WPS file is for one salary month: the payslips are of %s months.',
                                       len(months)))
        company = self.company_id[:1]
        currency = CURRENCIES[layout.wps_format]
        if company.currency_id.name != currency:
            problems.append(self.env._('The salaries of a %(format)s are paid in %(currency)s.',
                                       format=dict(layout._fields['wps_format'].selection)[layout.wps_format],
                                       currency=currency))
        employer_id = layout._wps_employer_id(company)
        account = company._wps_bank_account()
        code = (account.clearing_number or '').strip()
        if not employer_id:
            problems.append(self.env._('%s has no WPS Employer ID (Payroll settings).', company.name))
        elif layout.wps_format == 'qa' and not (employer_id.isdigit() and len(employer_id) in (7, 8)):
            problems.append(self.env._('The WPS Employer ID %s is not 7 or 8 digits.', employer_id))
        elif layout.wps_format == 'ae' and not (employer_id.isalnum() and 13 <= len(employer_id) <= 35):
            problems.append(self.env._('The WPS Employer ID %s is not made of 13 to 35 letters and digits.',
                                       employer_id))
        if not account:
            problems.append(self.env._('%s has no WPS Payer Account (Payroll settings).', company.name))
        elif not code:
            problems.append(self.env._('The payer account %s has no clearing number, the WPS code of its bank.',
                                       account.account_number))
        elif layout.wps_format == 'ae' and not (code.isdigit() and len(code) == 9):
            problems.append(self.env._('The routing code %s of the payer account is not 9 digits.', code))
        iban = account.sanitized_account_number or ''
        if account and layout.wps_format == 'qa' and not (iban.startswith('QA') and len(iban) == 29):
            problems.append(self.env._('The payer account %s is not a Qatar IBAN of 29 characters.', iban))
        return problems
