=================
Payroll WPS Files
=================

Part of `Odoo Mates HR <https://github.com/odoomates/hr>`_, the HR suite of Odoo Mates for Odoo 20
Community.

The salary files of the Wage Protection System (WPS) from the confirmed payslips: the Qatar SIF and the UAE
SIF, as Payroll Bank Files layouts, checked before they go to the bank.

Features
========

* Two layouts in Payroll > Configuration > Bank File Layouts: WPS Qatar SIF and WPS UAE SIF. Export them
  from a payslip batch (Export Bank File) or from the Action menu of the payslips.
* One record per payslip: WPS pays the whole net salary of an employee into one account.
* Qatar SIF: the employer record (a row of titles, then its values), then a row of titles and one record per
  employee: QID or visa number, bank short name, account, working days, net salary, basic salary, extra hours,
  extra income, deductions with their reason code and notes, and the housing, food, transportation and
  overtime allowances. Named ``SIF_<employer ID>_<bank short name>_<YYYYMMDD>_<HHMM>.csv``.
* UAE SIF: one EDR record per employee (person ID, routing code of the bank, IBAN, pay period, days in the
  period, fixed and variable pay, days of unpaid leave), an EVP record after it for the split of the
  variable pay, and the SCR record of the employer last, with the number of EDR records and their total.
  Named ``<employer ID on 13 digits><YYMMDDHHMMSS>.SIF``.
* The date and time in the name of the file are the ones in the file.
* The salary split by the codes of the salary rules or of their categories, set on each layout: basic salary,
  extra income (Qatar), variable pay (UAE), housing, food, transport, medical, annual passage, overtime and
  leave encashment. The defaults follow the structure of Odoo 20 HR Payroll: ``BASIC,HOURLY`` for the basic
  salary and the ``ALW`` category for the extra income. The deductions are what takes the basic salary and the
  extra income down to the net salary, so that the record always adds up; in the UAE, the fixed pay is the net
  salary less the variable pay.
* Checks before the file is sent, with the problems of Payroll Bank Files: a missing employer ID or payer
  account, a bank without its WPS code, an employee without a bank account, a QID that is not 11 digits, a
  person ID that is not 14 digits, an IBAN of the wrong country or length, a routing code that is not 9
  digits, a negative net salary, a pay period over two months, payslips of several months or companies in one
  file, salaries in another currency than QAR or AED, a payslip already in a bank file.
* Every column stays a column of File Layouts: change a value, a width or a title in the layout.
* Header Titles on any layout: a row of the titles of the header columns before the header.

Configuration
=============

#. Payroll > Configuration > Settings, WPS Salary Files: the WPS Employer ID of the company (the
   establishment ID) and the Payer Account the salaries are paid from. In Qatar, the Payer QID when a person
   pays from a personal account.
#. On the bank accounts of the company and of the employees, the Clearing Number is the WPS code of the bank:
   the bank short name in Qatar (e.g. QNB, CBQ, DBQ: the label reads Bank Short Name (WPS) on the accounts of
   Qatar), the 9-digit routing code in the UAE (Routing Code Agent).
#. On the employees: the Identification No is the QID (Qatar), the Visa No is used without a QID; the WPS
   Person ID is the 14-digit personal number of the Ministry of Human Resources (UAE).
#. On the layout, WPS tab: the codes of the salary rules for each part of the salary.

Usage
=====

#. Confirm the payslips of the month, in a batch.
#. Click Export Bank File on the batch and choose WPS Qatar SIF or WPS UAE SIF.
#. Check the preview and the problems, then click Download, and upload the file to the bank.

Formats
=======

Built from the public format guides of the banks: the WPS File Format Specifications published by Commercial
Bank of Qatar, its CIB WPS guide, and the SIF guides of Dubai Islamic Bank and Emirates Islamic.

UNCONFIRMED, not checked against a primary source yet:

* Qatar: the SIF Version (``1`` as in the example of the specification); the Number of Working days, here the
  days worked by the working schedule, while the example of the specification gives 30 for a full month; the
  bank short names of the banks not listed in the specification.
* UAE: the Salary Month is written MMYYYY as in the examples, while one guide spells it MM-YYYY; days on leave
  are rounded to whole days; whether every bank asks for the EVP record (Variable Pay Records can be turned off
  on the layout); the line ending of the file.

Planned: Saudi Arabia (Mudad), Oman, Kuwait and Bahrain, once their formats are confirmed.

Dependencies
============

* File Layouts (``om_file_layout``)
* Odoo 20 HR Payroll (``om_hr_payroll``)
* Payroll Bank Files (``om_hr_payroll_export``)

Support
=======

Odoo Mates, odoomates@gmail.com
