from datetime import date, datetime, time, timedelta

from odoo.tests import new_test_user, tagged

from odoo.addons.om_hr_portal.tests.common import HrPortalCase


@tagged('post_install', '-at_install')
class TestPortalShift(HrPortalCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.day = date.today() + timedelta(days=3)
        department = cls.env['hr.department'].create({'name': 'Portal Floor'})
        (cls.employee | cls.colleague).write({'department_id': department.id, 'tz': 'UTC'})
        morning = cls.env.ref('om_hr_shift.template_morning')
        evening = cls.env.ref('om_hr_shift.template_evening')
        Shift = cls.env['om.planning.slot']
        # the open shifts already there, e.g. of the demo data, are not those of the test
        Shift.search([('is_open', '=', True)]).unlink()
        cls.mine = Shift.create(morning._shift_values(cls.day, cls.employee))
        cls.theirs = Shift.create(evening._shift_values(cls.day + timedelta(days=1), cls.colleague))
        cls.open_shift = Shift.create(dict(evening._shift_values(cls.day + timedelta(days=2)),
                                           department_id=department.id))
        cls.draft = Shift.create(evening._shift_values(cls.day + timedelta(days=3), cls.employee))
        (cls.mine | cls.theirs | cls.open_shift).action_publish()

    def test_my_shifts(self):
        self.login_employee()
        page = self.get('/my/hr/shifts').text
        self.assertIn(self.day.strftime('%a %d %b'), page)
        self.assertNotIn((self.day + timedelta(days=3)).strftime('%a %d %b'), page, 'a draft is not shown')
        self.assertIn('/my/hr/shifts', self.get('/my/hr').text)

    def test_claim_and_swap(self):
        self.login_employee()
        self.url_open('/my/hr/shifts/claim', data={'csrf_token': self.csrf_token(), 'shift_id': self.open_shift.id})
        Request = self.env['om.planning.request']
        claim = Request.search([('request_type', '=', 'claim'), ('employee_id', '=', self.employee.id)])
        self.assertEqual((claim.slot_id, claim.state, claim.approval_state), (self.open_shift, 'pending', 'to_approve'))
        self.url_open('/my/hr/shifts/swap', data={'csrf_token': self.csrf_token(), 'shift_id': self.mine.id,
                                                  'target_shift_id': self.theirs.id})
        swap = Request.search([('request_type', '=', 'switch'), ('employee_id', '=', self.employee.id)])
        self.assertEqual((swap.target_slot_id, swap.state), (self.theirs, 'to_accept'))
        # the employee cannot answer for the colleague
        self.assertEqual(self.url_open('/my/hr/shifts/requests/%s/accept' % swap.id,
                                       data={'csrf_token': self.csrf_token()}).status_code, 404)
        self.authenticate(self.colleague_user.login, self.colleague_user.login)
        self.assertIn('Swaps Asked of You', self.get('/my/hr/shifts').text)
        self.url_open('/my/hr/shifts/requests/%s/accept' % swap.id, data={'csrf_token': self.csrf_token()})
        self.assertEqual((swap.state, swap.approval_state), ('pending', 'to_approve'),
                         'accepted: the manager approves now')

    def test_no_swap_of_someone_else_s_shift(self):
        self.login_employee()
        response = self.url_open('/my/hr/shifts/swap', data={
            'csrf_token': self.csrf_token(), 'shift_id': self.theirs.id, 'target_shift_id': self.mine.id})
        self.assertEqual(response.status_code, 404)

    def test_unavailability(self):
        self.login_employee()
        self.url_open('/my/hr/shifts/unavailable', data={
            'csrf_token': self.csrf_token(), 'date_from': str(self.day), 'reason': 'Wedding'})
        Leave = self.env['resource.calendar.leaves']
        unavailable = Leave.search([('resource_id', '=', self.employee.resource_id.id),
                                    ('shift_unavailability', '=', True)])
        self.assertEqual((unavailable.date_to.date(), unavailable.name), (self.day, 'Wedding'))
        self.assertIn('Wedding', self.mine.conflict_info)
        other = Leave.create({'resource_id': self.colleague.resource_id.id, 'shift_unavailability': True,
                              'date_from': unavailable.date_from, 'date_to': unavailable.date_to})
        response = self.url_open('/my/hr/shifts/unavailable/%s/delete' % other.id,
                                 data={'csrf_token': self.csrf_token()})
        self.assertEqual(response.status_code, 404)
        self.url_open('/my/hr/shifts/unavailable/%s/delete' % unavailable.id, data={'csrf_token': self.csrf_token()})
        self.assertFalse(unavailable.exists())

    def counters(self):
        return self.make_jsonrpc_request('/my/counters', {'counters': {'planning_slot_count': 'service_category'}})

    def test_one_shift_page_for_the_employees(self):
        self.login_employee()
        self.assertEqual(self.counters()['planning_slot_count'], 0, 'no Planning card for an employee')
        response = self.get('/my/planning')
        self.assertIn(response.status_code, (302, 303))
        self.assertTrue(response.headers['Location'].endswith('/my/hr/shifts'))

    def test_past_shifts(self):
        """ The employees keep what the planning page showed them: their shifts of the last 30 days. """
        past_day = date.today() - timedelta(days=5)
        worked = self.env['om.planning.slot'].create(
            self.env.ref('om_hr_shift.template_morning')._shift_values(past_day, self.employee))
        worked.action_publish()
        self.login_employee()
        label = past_day.strftime('%a %d %b')
        self.assertNotIn(label, self.get('/my/hr/shifts').text, 'upcoming shifts only by default')
        self.assertIn(label, self.get('/my/hr/shifts?past=1').text)
        response = self.get('/my/planning?past=1')
        self.assertTrue(response.headers['Location'].endswith('/my/hr/shifts?past=1'))

    def test_planning_page_kept_for_the_others(self):
        """ The planning also plans people who are not employees: they keep its card and its page. """
        user = new_test_user(self.env, 'om_planning_contractor', groups='base.group_portal')
        resource = self.env['resource.resource'].create({'name': 'Planning Contractor', 'user_id': user.id,
                                                          'tz': 'UTC'})
        start = datetime.combine(self.day, time(9))
        slot = self.env['om.planning.slot'].create({
            'resource_ids': [(6, 0, resource.ids)], 'start_datetime': start,
            'end_datetime': start + timedelta(hours=4)})
        slot.action_publish()
        self.authenticate(user.login, user.login)
        self.assertEqual(self.counters()['planning_slot_count'], 1)
        response = self.get('/my/planning')
        self.assertEqual(response.status_code, 200)

    def test_ask_to_leave(self):
        self.login_employee()
        page = self.get('/my/hr/shifts').text
        self.assertIn('/planning/ics/%s.ics' % self.employee.resource_id._planning_get_access_token(), page)
        self.assertIn('Ask to leave', page)
        self.url_open('/my/hr/shifts/leave', data={'csrf_token': self.csrf_token(), 'shift_id': self.mine.id})
        leaving = self.env['om.planning.request'].search([('request_type', '=', 'unassign'),
                                                          ('employee_id', '=', self.employee.id)])
        self.assertEqual((leaving.slot_id, leaving.state, leaving.approval_state),
                         (self.mine, 'pending', 'to_approve'))
        self.assertIn('Asked to leave', self.get('/my/hr/shifts').text)
        leaving.sudo()._shift_apply(self.env.user)
        self.assertNotIn(self.employee.resource_id, self.mine.resource_ids, 'approved: off the shift')

    def test_no_leave_of_someone_else_s_shift(self):
        self.login_employee()
        response = self.url_open('/my/hr/shifts/leave', data={'csrf_token': self.csrf_token(),
                                                              'shift_id': self.theirs.id})
        self.assertEqual(response.status_code, 404)
