======================
 HR Sign in Documents
======================

Part of `Odoo Mates HR <https://github.com/odoomates/hr>`_, the HR suite of Odoo Mates for Odoo 20
Community.

Keeps the signed PDF of each document concerning an employee in the folder of the employee in Documents
(``om_document``).

Features
========

* Once everyone signed, the signed PDF goes to the folder of the employee the request is about: a policy
  the employee answered by signing, a document sent from **Request Signature** on the employee, a
  contract printed from a template, or the handover form of an asset.
* The document is linked to what was signed, e.g. the answer to the policy, and to the employee; the
  signature request keeps its own PDF and links to the document.
* The requests that concern no employee, e.g. a contract with a customer, are left out.

Configuration
=============

* **Employees > Configuration > Settings > Signed Documents in the Employee Folder**: on by default; turn
  it off for the company.

Usage
=====

#. Send a policy, a contract or any document for signature as usual.
#. Once signed, find the signed PDF in the folder of the employee, in **Documents > Employees**.

Dependencies
============

* ``om_hr_sign`` (HR Sign)
* ``om_hr_document`` (HR Documents)

Installs by itself with HR Sign and HR Documents.

Support
=======

Odoo Mates, odoomates@gmail.com
