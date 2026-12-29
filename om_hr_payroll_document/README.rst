=======================
 Payslips in Documents
=======================

Part of `Odoo Mates HR <https://github.com/odoomates/hr>`_, the HR suite of Odoo Mates for Odoo 20
Community.

Keeps the PDF of each confirmed payslip in Documents (``om_document``), in a Payslips folder reached by
payroll only.

Features
========

* Confirming a payslip files its PDF in Documents, in a folder per employee inside the **Payslips**
  folder. The document is linked to the payslip and to the employee, with the contact of the employee.
* The PDFs are made in the background, a few at a time: confirming a batch of hundreds of payslips stays
  quick.
* The payslips show the wages: the Payslips folder is read by the payroll officers and managed by the
  payroll managers, not by every HR officer.
* A payslip set back to draft or cancelled has its document archived; confirmed again, it gets a new one.
* Only the payslips confirmed once the module is installed are filed, not the earlier ones.

Configuration
=============

* **Payroll > Configuration > Settings > Payslips > Payslips in Documents**: on by default; choose the
  folder, or turn it off for the company.

Usage
=====

#. Confirm the payslips as usual.
#. Find their PDFs in **Documents > Payslips**, a folder per employee.

Dependencies
============

* ``om_hr_payroll`` (Payroll)
* ``om_hr_document`` (HR Documents)

Installs by itself with Payroll and HR Documents.

Support
=======

Odoo Mates, odoomates@gmail.com
