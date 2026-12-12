from odoo import fields, models


class FileExportWizard(models.TransientModel):
    _inherit = 'file.export.wizard'

    def _export(self):
        if not self.layout_id.wps_format:
            return super()._export()
        # one moment for the whole file: a WPS file gives the date and time it was made in its name and in its
        # content, and the bank rejects the file when they differ; the employer is the company of the payslips
        wizard = self.with_context(file_layout_now=fields.Datetime.now())
        company = self._get_records().company_id[:1]
        if company:
            wizard = wizard.with_company(company)
        return super(FileExportWizard, wizard)._export()
