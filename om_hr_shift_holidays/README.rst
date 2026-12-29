=====================================
Shifts and Time Off in the Planning
=====================================

Part of `Odoo Mates HR <https://github.com/odoomates/hr>`_, the HR suite of Odoo Mates for Odoo 20
Community.

Bridge between Shifts and Time Off in the Planning (``om_planning_holidays``): a time off that takes an
employee off their shifts still counts their working hours.

Features
========

* The published shifts are the working schedule of a rostered employee. With the *Approved Time Off*
  policy **Unassign the employee** (Planning settings), an approved time off takes the employee off
  their shifts and opens them to the others: the hours of those shifts stay on the schedule of the
  employee, kept by the time off. The time off, the work entries and the payroll still count them as
  working hours on time off.
* A refused or cancelled time off, or one sent back to approval, removes the hours it kept: the shifts
  went to the others, the days are free again.
* With the other policies the shifts stay with the employee and show the time off as a conflict; the
  time off still to approve is a conflict too, rostered employees included.

Configuration
=============

* Settings > Planning > Time Off: *Approved Time Off*.

Dependencies
============

* Installs by itself with Shifts (``om_hr_shift``) and Time Off in the Planning
  (``om_planning_holidays``).

Support
=======

Odoo Mates, odoomates@gmail.com
