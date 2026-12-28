import logging
from odoo import fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)
DEFAULT_APPS_SCRIPT_URL = 'https://script.google.com/macros/s/AKfycbz0dmR_D6HrgYRhEwI2ahaT2Xkhcpws90ug1xdXI-glaltzhmzgqZYGWA2_jFrmOjog/exec'


class ResUsersLaundryExt(models.Model):
    _inherit = 'res.users'
    laundry_role = fields.Selection([
        ('owner', 'Owner / Admin'),
        ('kasir', 'Kasir / Front Desk'),
        ('operator', 'Operator Cuci & Packing'),
        ('qc', 'QC / Locker Staff'),
    ], string='Role Laundry', default='kasir')
    laundry_password_hint = fields.Char(string='Catatan Password Terakhir')
    laundry_password_updated_at = fields.Datetime(string='Terakhir Ganti Password', readonly=True)

    def action_open_password_editor(self):
        self.ensure_one()
        wiz = self.env['laundry.user.password.wizard'].create({
            'user_id': self.id,
            'previous_password_note': self.laundry_password_hint or '(Belum pernah dicatat di modul)',
            'last_updated_at': self.laundry_password_updated_at,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': 'Edit Password User',
            'res_model': 'laundry.user.password.wizard',
            'res_id': wiz.id,
            'view_mode': 'form',
            'target': 'new',
        }


class LaundryUserPasswordWizard(models.TransientModel):
    _name = 'laundry.user.password.wizard'
    _description = 'Form Edit Password User Laundry'
    user_id = fields.Many2one('res.users', string='Akun User', required=True, readonly=True)
    user_login = fields.Char(string='Login ID', related='user_id.login', readonly=True)
    previous_password_note = fields.Char(string='Password Sebelumnya (Catatan)', readonly=True)
    last_updated_at = fields.Datetime(string='Waktu Update Terakhir', readonly=True)
    new_password = fields.Char(string='Password Baru', required=False)
    confirm_password = fields.Char(string='Konfirmasi Password Baru', required=False)
    save_note_visible = fields.Boolean(string='Simpan sebagai Catatan Password Terakhir', default=True)

    def action_apply_password(self):
        self.ensure_one()
        if not self.new_password or len(self.new_password) < 4:
            raise UserError('Password baru minimal 4 karakter.')
        if self.new_password != self.confirm_password:
            raise UserError('Konfirmasi password baru tidak cocok.')
        now = fields.Datetime.now()
        vals = {
            'password': self.new_password,
            'laundry_password_updated_at': now,
        }
        if self.save_note_visible:
            vals['laundry_password_hint'] = self.new_password
        self.user_id.sudo().write(vals)
        cfg = self.env['laundry.sync.config'].get_active_config()
        if cfg.auto_sync and (cfg.webapp_url or DEFAULT_APPS_SCRIPT_URL):
            try:
                cfg._call_apps_script(method='POST', payload={
                    'action': 'sync_audit',
                    'audit': {
                        'order_name': 'USER_MGMT',
                        'user_name': self.env.user.name,
                        'role_label': dict(self.env.user._fields['laundry_role'].selection).get(self.env.user.laundry_role, 'Admin'),
                        'action_type': 'PASSWORD_CHANGE',
                        'detail': 'Ubah password user %s (%s)' % (self.user_id.name, self.user_id.login),
                    },
                })
            except Exception as exc:
                _logger.warning('Sync audit password gagal: %s', exc)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Password Berhasil Diubah!',
                'message': 'Password untuk %s (%s) sudah diperbarui.' % (self.user_id.name, self.user_id.login),
                'type': 'success',
                'sticky': False,
            },
        }