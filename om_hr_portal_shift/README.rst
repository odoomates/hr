===================
 HR Portal: Shifts
===================

Part of `Odoo Mates HR <https://github.com/odoomates/hr>`_, the HR suite of Odoo Mates for Odoo 20
Community.

Lets the employees follow their shifts and ask for changes on the website portal.

Features
========

* A **Shifts** card on My HR opens ``/my/hr/shifts``.
* **My Upcoming Shifts**: the published shifts of the employee from today on. **Ask to leave** sends a
  request to be taken off a shift, approved like the claims; once approved, the shift is open to the
  others.
* **My shifts of the last 30 days**: a link under the upcoming shifts shows the shifts already worked.
* **Calendar feed (ICS)**: the address to subscribe to their shifts in a calendar app.
* **Open Shifts**: the published open shifts of their company the employee may claim; **Claim** sends
  the claim for approval.
* **Swap a Shift**: one of their shifts against a published shift of a colleague of the same
  department, with a word for the colleague; the request goes to the colleague.
* **Swaps Asked of You**: the colleague asked accepts or declines the swap.
* **Days I Cannot Work**: add or remove the days the employee is not available; they show on the roster
  of the planners.
* The last 20 requests made by or asked of the employee, with whom they wait for and their status.
* Each employee sees only their own records: changing an id in the address gives a page not found,
  not someone else's record.
* One shift page for the employees: the Planning card of the portal is hidden for them, and
  ``/my/planning`` leads to ``/my/hr/shifts``. The people planned who are not employees keep the
  Planning page.

The addresses of the pages and forms are the same as with the former Shifts.

Usage
=====

#. The employee opens **My HR > Shifts**.
#. They claim an open shift, ask to leave one of theirs, ask a colleague for a swap, answer the swaps
   asked of them, or add the days they cannot work.

Dependencies
============

* ``om_hr_portal`` (HR Portal)
* ``om_hr_shift`` (Shifts)

Installs by itself with HR Portal and Shifts.

Support
=======

Odoo Mates, odoomates@gmail.com
