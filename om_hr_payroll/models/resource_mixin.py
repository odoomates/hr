from collections import defaultdict
from datetime import timedelta
from pytz import utc
from odoo import models
from odoo.tools import float_utils

ROUNDING_FACTOR = 16


class ResourceMixin(models.AbstractModel):
    _inherit = "resource.mixin"

    def _get_work_days_data(self, from_datetime, to_datetime, compute_leaves=True, calendar=None, domain=None):
        """
            By default the resource calendar is used, but it can be
            changed using the `calendar` argument.

            `domain` is used in order to recognise the leaves to take,
            None means default value ('count_as', '=', 'absence')

            Returns a dict {'days': n, 'hours': h} containing the
            quantity of working time expressed as days and as hours.
        """
        resource = self.resource_id
        calendar = calendar or self.resource_calendar_id
        resources_per_tz = resource._get_resources_per_tz()

        # naive datetimes are made explicit in UTC
        if not from_datetime.tzinfo:
            from_datetime = from_datetime.replace(tzinfo=utc)
        if not to_datetime.tzinfo:
            to_datetime = to_datetime.replace(tzinfo=utc)

        # total hours per day: retrieve attendances with one extra day margin,
        # in order to compute the total hours on the first and last days
        from_full = from_datetime - timedelta(days=1)
        to_full = to_datetime + timedelta(days=1)
        intervals = calendar._attendance_intervals_batch(from_full, to_full, resources_per_tz)
        day_total = defaultdict(float)
        for start, stop, meta in intervals[resource.id]:
            day_total[start.date()] += (stop - start).total_seconds() / 3600

        # actual hours per day
        if compute_leaves:
            intervals = calendar._work_intervals_batch(from_datetime, to_datetime, resources_per_tz, domain)
        else:
            intervals = calendar._attendance_intervals_batch(from_datetime, to_datetime, resources_per_tz)
        day_hours = defaultdict(float)
        for start, stop, meta in intervals[resource.id]:
            day_hours[start.date()] += (stop - start).total_seconds() / 3600

        # compute number of days as quarters
        if calendar._is_flexible():
            # a flexible calendar spreads its weekly hours from the first day of the range asked for, so the hours of
            # the margin above fall on other days: its days are counted on its average hours per day instead
            hours_per_day = calendar.hours_per_day or calendar.hours_per_week / 7
            days = sum(
                float_utils.round(ROUNDING_FACTOR * hours / hours_per_day) / ROUNDING_FACTOR
                for hours in day_hours.values()
            ) if hours_per_day else 0
        else:
            days = sum(
                float_utils.round(ROUNDING_FACTOR * day_hours[day] / day_total[day]) / ROUNDING_FACTOR
                for day in day_hours
            )
        return {
            'days': days,
            'hours': sum(day_hours.values()),
        }

    def list_leaves(self, from_datetime, to_datetime, calendar=None, domain=None):
        """
            By default the resource calendar is used, but it can be
            changed using the `calendar` argument.

            `domain` is used in order to recognise the leaves to take,
            None means default value ('count_as', '=', 'absence')

            Returns a list of tuples (day, hours, resource.calendar.leaves)
            for each leave in the calendar.
        """
        resource = self.resource_id
        calendar = calendar or self.resource_calendar_id
        resources_per_tz = resource._get_resources_per_tz()

        # naive datetimes are made explicit in UTC
        if not from_datetime.tzinfo:
            from_datetime = from_datetime.replace(tzinfo=utc)
        if not to_datetime.tzinfo:
            to_datetime = to_datetime.replace(tzinfo=utc)

        attendances = calendar._attendance_intervals_batch(from_datetime, to_datetime, resources_per_tz)[resource.id]
        leaves = calendar._leave_intervals_batch(from_datetime, to_datetime, resources_per_tz, domain)[resource.id]
        result = []
        for start, stop, leave in (leaves & attendances):
            if len(leave) == 1:
                result.append((start.date(), (stop - start).total_seconds() / 3600, leave))
                continue
            # time off following each other or overlapping come merged in one interval: give each its own part
            # of it, an hour that two of them cover going to the first one
            cursor = start
            for record in leave.sorted('date_from'):
                record_start = max(cursor, record.date_from.replace(tzinfo=utc))
                record_stop = min(stop, record.date_to.replace(tzinfo=utc))
                if record_stop > record_start:
                    result.append((start.date(), (record_stop - record_start).total_seconds() / 3600, record))
                    cursor = record_stop
        return result
