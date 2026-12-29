=======================
 HR Documents: Prints
=======================

Part of `Odoo Mates HR <https://github.com/odoomates/hr>`_, the HR suite of Odoo Mates for Odoo 20
Community.

Keeps the PDF of each print about an employee, such as a certificate or an asset handover form, in the
folder of the employee in Documents (``om_document``).

Features
========

* Each print of a template about an employee, or about a record of an employee (an asset assignment, a
  contract version...), is filed in the folder of the employee, linked to the record printed.
* A template filing its prints as a document type (**File as Document**) keeps doing so; its documents
  go to the folder of the employee as well, rather than to the Expiring Documents folder.
* A cancelled print has its document archived.
* The prints about anything else, e.g. a letter to a customer, are left out.

Configuration
=============

* **Employees > Configuration > Settings > Prints in the Employee Folder**: on by default; turn it off for
  the company.
* Set **File as Document** on a template to give its prints a document type, e.g. with an expiry for a
  No Objection Certificate.

Usage
=====

#. Issue a certificate or an asset handover form as usual.
#. Find its PDF in the folder of the employee, in **Documents > Employees**.

Dependencies
============

* ``om_hr_document`` (HR Documents)
* ``om_print_template_document`` (Print Templates: Documents)

Installs by itself with HR Documents and Print Templates: Documents.

Support
=======

Odoo Mates, odoomates@gmail.com
