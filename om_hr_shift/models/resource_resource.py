from datetime import UTC

from odoo import models
from odoo.tools.intervals import Intervals


class ResourceResource(models.Model):
    _inherit = 'resource.resource'

    def _planning_leave_intervals(self, start, stop):
        """ The time off of a rostered employee is kept on their roster schedule, which is the schedule of their
            contract only from the day they are rostered: before that day, it is not their current schedule yet,
            and its time off is read too. """
        result = super()._planning_leave_intervals(start, stop)
        def roster(resource):
            return resource.employee_id[:1].roster_calendar_id

        rostered = self.sudo().filtered(lambda resource: roster(resource) and roster(resource) != resource.calendar_id)
        if not rostered:
            return result
        start, stop = self._planning_utc(start), self._planning_utc(stop)
        for calendar, resources in rostered.grouped(roster).items():
            leaves = calendar._leave_intervals_batch(start, stop, resources_per_tz=resources._get_resources_per_tz())
            for resource in resources:
                result[resource.id] = result[resource.id] | Intervals([
                    (begin.astimezone(UTC), end.astimezone(UTC), records)
                    for begin, end, records in leaves.get(resource.id, [])
                ])
        return result
