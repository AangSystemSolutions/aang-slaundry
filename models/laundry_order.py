from collections import defaultdict
from datetime import timedelta
import logging
import requests

from odoo import api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)
DEFAULT_APPS_SCRIPT_URL = 'https://script.google.com/macros/s/AKfycbz0dmR_D6HrgYRhEwI2ahaT2Xkhcpws90ug1xdXI-glaltzhmzgqZYGWA2_jFrmOjog/exec'


class LaundrySyncConfig(models.Model):
    _name = 'laundry.sync.config'
    _description = 'Konfigurasi Integrasi Google Apps Script, Drive & Sheets'

    name = fields.Char(string='Nama Koneksi', required=True, default='Koneksi Google Drive & Sheets')
    webapp_url = fields.Char(
        string='URL Web App Apps Script (/exec)',
        default=lambda self: DEFAULT_APPS_SCRIPT_URL,
    )
    drive_folder_url = fields.Char(
        string='Link Folder Google Drive',
        default='https://drive.google.com/drive/folders/18HudeeMHBnS_9NRx06xngucIvC5AB3Hs?usp=sharing',
    )
    spreadsheet_url = fields.Char(
        string='Link Google Sheets Database',
        default='https://docs.google.com/spreadsheets/d/1vdWNaTwH7jd6S30vkCuay1Dn1fYaaWb5AEUrkq7JSXE/edit?usp=sharing',
    )
    auto_sync = fields.Boolean(string='Auto-Sync Saat Status / Data Berubah', default=True)
    last_sync_at = fields.Datetime(string='Sinkronisasi Terakhir', readonly=True)
    last_sync_message = fields.Char(string='Status Koneksi Terakhir', readonly=True)

    @api.model
    def get_active_config(self):
        cfg = self.search([], limit=1)
        if not cfg:
            cfg = self.create({'name': 'Koneksi Google Drive & Sheets', 'webapp_url': DEFAULT_APPS_SCRIPT_URL})
        return cfg

    def _call_apps_script(self, method='POST', params=None, payload=None):
        self.ensure_one()
        url = (self.webapp_url or DEFAULT_APPS_SCRIPT_URL or '').strip()
        if not url:
            raise UserError('URL Web App Apps Script belum diisi.')
        try:
            if method == 'GET':
                resp = requests.get(url, params=params or {}, timeout=30)
            else:
                resp = requests.post(url, json=payload or {}, timeout=45)
            resp.raise_for_status()
            data = resp.json()
            if data.get('status') != 'ok':
                raise UserError('Apps Script Error: %s' % data.get('message', 'Unknown error'))
            return data
        except requests.exceptions.RequestException as exc:
            raise UserError('Gagal terhubung ke Google Apps Script: %s' % exc)

    def action_test_connection(self):
        self.ensure_one()
        data = self._call_apps_script(method='GET', params={'action': 'ping'})
        msg = '%s | Sheet: %s | Folder: %s' % (
            data.get('message', 'OK'),
            data.get('spreadsheet_name', '-'),
            data.get('drive_folder_name', '-'),
        )
        self.write({'last_sync_at': fields.Datetime.now(), 'last_sync_message': msg})
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': 'Koneksi Berhasil!', 'message': msg, 'type': 'success', 'sticky': False},
        }

    def action_sync_all_data(self):
        self.ensure_one()
        Order = self.env['laundry.order']
        Locker = self.env['laundry.locker']
        Service = self.env['laundry.service']

        orders = Order.search([], order='order_date desc, id desc')
        lockers = Locker.search([], order='code asc')
        services = Service.search([], order='service_type, name')

        payload = {
            'action': 'sync_all',
            'orders': [o._prepare_sheet_payload() for o in orders],
            'lockers': [{
                'code': l.code,
                'name': l.name,
                'size': dict(l._fields['size'].selection).get(l.size, l.size),
                'status': dict(l._fields['status'].selection).get(l.status, l.status),
                'current_order': l.current_order_id.name if l.current_order_id else '-',
            } for l in lockers],
            'services': [{
                'name': s.name,
                'service_type': dict(s._fields['service_type'].selection).get(s.service_type, s.service_type),
                'unit': dict(s._fields['unit'].selection).get(s.unit, s.unit),
                'price': s.price,
                'duration_hours': s.duration_hours,
                'active': s.active,
            } for s in services],
        }

        data = self._call_apps_script(method='POST', payload=payload)
        now = fields.Datetime.now()
        msg = data.get('message', 'Sync massal selesai.')
        self.write({'last_sync_at': now, 'last_sync_message': msg})
        if orders:
            orders.write({'last_sync_date': now, 'sync_status': 'synced'})
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': 'Sync Google Sheets Berhasil!', 'message': msg, 'type': 'success', 'sticky': False},
        }


class LaundryService(models.Model):
    _name = 'laundry.service'
    _description = 'Master Layanan & Tarif Laundry'
    _order = 'service_type, name'

    name = fields.Char(string='Nama Layanan', required=True)
    service_type = fields.Selection([
        ('kiloan', 'Laundry Kiloan'),
        ('dry_clean', 'Dry Clean / Satuan'),
        ('express', 'Express / Locker'),
    ], string='Kategori', required=True, default='kiloan')
    unit = fields.Selection([('kg', 'Kg'), ('pcs', 'Pcs'), ('pasang', 'Pasang')], string='Satuan', required=True, default='kg')
    price = fields.Float(string='Tarif (Rp)', required=True)
    duration_hours = fields.Integer(string='Estimasi Selesai (Jam)', default=24)
    active = fields.Boolean(string='Aktif', default=True)


class LaundryLocker(models.Model):
    _name = 'laundry.locker'
    _description = 'Master Express Locker'
    _order = 'code'

    name = fields.Char(string='Nama Loker', required=True)
    code = fields.Char(string='Kode Loker', required=True)
    size = fields.Selection([
        ('small', 'Small (<= 5 Kg)'),
        ('medium', 'Medium (6-10 Kg)'),
        ('large', 'Large / Bedcover'),
    ], string='Ukuran', default='medium', required=True)
    status = fields.Selection([
        ('available', 'Tersedia'),
        ('occupied', 'Terisi'),
        ('maintenance', 'Perawatan'),
    ], string='Status', default='available', required=True)
    current_order_id = fields.Many2one('laundry.order', string='Order Aktif', readonly=True)


class LaundryOrderAudit(models.Model):
    _name = 'laundry.order.audit'
    _description = 'Riwayat Edit & Role Order Laundry'
    _order = 'create_date desc, id desc'

    order_id = fields.Many2one('laundry.order', string='Order', required=True, ondelete='cascade')
    user_id = fields.Many2one('res.users', string='User Login', required=True, default=lambda self: self.env.user)
    user_login = fields.Char(string='Login ID', related='user_id.login', store=True)
    role_label = fields.Char(string='Role', required=True)
    action_type = fields.Char(string='Aksi', required=True)
    detail = fields.Text(string='Detail Perubahan')
    edited_at = fields.Datetime(string='Waktu Edit', default=fields.Datetime.now, required=True)


class LaundryOrder(models.Model):
    _name = 'laundry.order'
    _description = 'Order Laundry'
    _order = 'order_date desc, id desc'

    name = fields.Char(string='No. Order', required=True, copy=False, readonly=True, default='New')
    customer_id = fields.Many2one('res.partner', string='Pelanggan', required=True)
    customer_phone = fields.Char(string='No. WhatsApp / HP', related='customer_id.phone', readonly=False)
    order_date = fields.Datetime(string='Tanggal Masuk', default=fields.Datetime.now, required=True)
    deadline_date = fields.Datetime(string='Estimasi Selesai (SLA)', compute='_compute_deadline', store=True, readonly=False)
    service_type = fields.Selection([
        ('kiloan', 'Laundry Kiloan'),
        ('dry_clean', 'Dry Clean / Satuan'),
        ('express', 'Express / Locker'),
    ], string='Tipe Order', default='kiloan', required=True)
    locker_id = fields.Many2one('laundry.locker', string='Express Locker', domain="[('status', '=', 'available')]")
    line_ids = fields.One2many('laundry.order.line', 'order_id', string='Rincian Cucian')
    audit_ids = fields.One2many('laundry.order.audit', 'order_id', string='Riwayat Pengeditan')

    # Pencatatan Login & Role
    operator_role = fields.Selection([
        ('owner', 'Owner / Admin'),
        ('kasir', 'Kasir / Front Desk'),
        ('operator', 'Operator Cuci & Packing'),
        ('qc', 'QC / Locker Staff'),
    ], string='Role Operator', default='kasir', required=True)
    last_editor_id = fields.Many2one('res.users', string='Diedit Oleh (Login)', readonly=True)
    last_editor_role = fields.Char(string='Role Terakhir', readonly=True)
    last_edited_at = fields.Datetime(string='Waktu Edit Terakhir', readonly=True)

    # Mode Edit & Save eksplisit di UI
    is_locked = fields.Boolean(string='Kunci Form (Read-Only)', default=False)

    currency_id = fields.Many2one('res.currency', string='Mata Uang', default=lambda self: self.env.company.currency_id, required=True)
    total_weight = fields.Float(string='Total Berat (Kg)', compute='_compute_totals', store=True)
    total_qty = fields.Float(string='Total Qty', compute='_compute_totals', store=True)
    amount_total = fields.Monetary(string='Total Tagihan', compute='_compute_totals', store=True, currency_field='currency_id')
    payment_status = fields.Selection([
        ('unpaid', 'Belum Bayar'),
        ('dp', 'DP / Sebagian'),
        ('paid', 'Lunas'),
    ], string='Status Pembayaran', default='unpaid', required=True)
    payment_method = fields.Selection([
        ('cash', 'Tunai (Cash)'),
        ('qris', 'QRIS'),
        ('transfer', 'Transfer Bank'),
    ], string='Metode Bayar', default='qris')
    amount_paid = fields.Monetary(string='Nominal Dibayar', currency_field='currency_id')
    state = fields.Selection([
        ('draft', 'Diterima & Timbang'),
        ('washing', 'Proses Cuci'),
        ('drying', 'Pengeringan'),
        ('ironing', 'Setrika & Packing'),
        ('ready', 'Siap Ambil / Loker'),
        ('done', 'Selesai'),
        ('cancel', 'Dibatalkan'),
    ], string='Status Cucian', default='draft', required=True, group_expand='_expand_states')
    notes = fields.Text(string='Catatan Noda / Parfum / Instruksi Khusus')

    photo_before_file = fields.Binary(string='Pilih File Foto Terima', attachment=False)
    photo_before_filename = fields.Char(string='Nama File Foto Terima')
    photo_after_file = fields.Binary(string='Pilih File Foto Packing', attachment=False)
    photo_after_filename = fields.Char(string='Nama File Foto Packing')
    drive_photo_before_url = fields.Char(string='Link Foto Terima (Google Drive)')
    drive_photo_after_url = fields.Char(string='Link Foto Packing (Google Drive)')
    sync_status = fields.Selection([('pending', 'Belum Sync'), ('synced', 'Tersinkron')], string='Status Cloud Sheets', default='pending', readonly=True)
    last_sync_date = fields.Datetime(string='Terakhir Sync Sheets', readonly=True)

    def _resolve_role_label(self):
        role_map = dict(self._fields['operator_role'].selection)
        if self.operator_role:
            return role_map.get(self.operator_role, self.operator_role)
        if self.env.user.has_group('base.group_system'):
            return 'Owner / Admin'
        return 'Staff / Kasir'

    def _record_audit(self, action_type, detail=''):
        now = fields.Datetime.now()
        cfg = self.env['laundry.sync.config'].get_active_config()
        for rec in self:
            role_label = rec._resolve_role_label()
            rec.env['laundry.order.audit'].create({
                'order_id': rec.id,
                'user_id': rec.env.user.id,
                'role_label': role_label,
                'action_type': action_type,
                'detail': detail,
                'edited_at': now,
            })
            rec.sudo().write({
                'last_editor_id': rec.env.user.id,
                'last_editor_role': role_label,
                'last_edited_at': now,
            })
            if cfg.auto_sync and (cfg.webapp_url or DEFAULT_APPS_SCRIPT_URL):
                try:
                    cfg._call_apps_script(method='POST', payload={
                        'action': 'sync_audit',
                        'audit': {
                            'order_name': rec.name,
                            'user_name': rec.env.user.name,
                            'role_label': role_label,
                            'action_type': action_type,
                            'detail': detail,
                        },
                    })
                except Exception as exc:
                    _logger.warning('Sync audit ke Sheets gagal untuk %s: %s', rec.name, exc)

    @api.model
    def _expand_states(self, states, domain):
        return ['draft', 'washing', 'drying', 'ironing', 'ready', 'done']

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('laundry.order') or 'New'
        records = super().create(vals_list)
        records._record_audit('CREATE', 'Order dibuat oleh %s' % self.env.user.name)
        records._try_auto_sync()
        return records

    def write(self, vals):
        tracked_keys = [k for k in vals.keys() if k not in ('last_editor_id', 'last_editor_role', 'last_edited_at', 'last_sync_date', 'sync_status', 'is_locked')]
        res = super().write(vals)
        if tracked_keys and not self.env.context.get('skip_audit'):
            summary = ', '.join(tracked_keys[:6])
            self.with_context(skip_audit=True)._record_audit('EDIT', 'Field diubah: %s' % summary)
        return res

    def action_enable_edit(self):
        self.write({'is_locked': False})
        self._record_audit('EDIT_MODE', 'Membuka mode edit order')

    def action_save_and_sync(self):
        self.write({'is_locked': True})
        self._record_audit('SAVE', 'Menyimpan perubahan order secara eksplisit')
        return self.action_sync_to_sheets()

    def action_switch_user_session(self):
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/login',
            'target': 'self',
        }

    @api.depends('order_date', 'line_ids.service_id.duration_hours')
    def _compute_deadline(self):
        for rec in self:
            if rec.order_date:
                durations = rec.line_ids.mapped('service_id.duration_hours')
                hours = max(durations) if durations else 24
                rec.deadline_date = rec.order_date + timedelta(hours=hours)
            else:
                rec.deadline_date = False

    @api.depends('line_ids.qty', 'line_ids.subtotal', 'line_ids.unit')
    def _compute_totals(self):
        for rec in self:
            rec.total_weight = sum(line.qty for line in rec.line_ids if line.unit == 'kg')
            rec.total_qty = sum(line.qty for line in rec.line_ids)
            rec.amount_total = sum(line.subtotal for line in rec.line_ids)

    def _prepare_sheet_payload(self):
        self.ensure_one()
        service_map = dict(self._fields['service_type'].selection)
        pay_status_map = dict(self._fields['payment_status'].selection)
        pay_method_map = dict(self._fields['payment_method'].selection)
        state_map = dict(self._fields['state'].selection)
        return {
            'name': self.name,
            'order_date': self.order_date.strftime('%Y-%m-%d %H:%M') if self.order_date else '',
            'deadline_date': self.deadline_date.strftime('%Y-%m-%d %H:%M') if self.deadline_date else '',
            'customer': self.customer_id.name or '',
            'customer_phone': self.customer_phone or '',
            'service_type': service_map.get(self.service_type, self.service_type or ''),
            'locker': self.locker_id.code if self.locker_id else '-',
            'total_weight': round(self.total_weight, 2),
            'total_qty': round(self.total_qty, 2),
            'amount_total': round(self.amount_total, 0),
            'amount_paid': round(self.amount_paid, 0),
            'payment_status': pay_status_map.get(self.payment_status, self.payment_status or ''),
            'payment_method': pay_method_map.get(self.payment_method, self.payment_method or ''),
            'state': state_map.get(self.state, self.state or ''),
            'drive_photo_before_url': self.drive_photo_before_url or '',
            'drive_photo_after_url': self.drive_photo_after_url or '',
            'notes': self.notes or '',
        }

    def _try_auto_sync(self):
        cfg = self.env['laundry.sync.config'].get_active_config()
        if not (cfg.auto_sync and (cfg.webapp_url or DEFAULT_APPS_SCRIPT_URL)):
            return
        for rec in self:
            try:
                cfg._call_apps_script(method='POST', payload={'action': 'sync_order', 'order': rec._prepare_sheet_payload()})
                rec.write({'sync_status': 'synced', 'last_sync_date': fields.Datetime.now()})
            except Exception as exc:
                _logger.warning('Auto-sync Sheets gagal untuk %s: %s', rec.name, exc)

    def action_sync_to_sheets(self):
        cfg = self.env['laundry.sync.config'].get_active_config()
        last_msg = ''
        for rec in self:
            data = cfg._call_apps_script(method='POST', payload={'action': 'sync_order', 'order': rec._prepare_sheet_payload()})
            last_msg = data.get('message', 'Order tersinkron.')
            rec.write({'sync_status': 'synced', 'last_sync_date': fields.Datetime.now()})
        cfg.write({'last_sync_at': fields.Datetime.now(), 'last_sync_message': last_msg})
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': 'Tersimpan & Tersinkron!', 'message': last_msg, 'type': 'success', 'sticky': False},
        }

    def _upload_photo_to_drive(self, photo_type):
        self.ensure_one()
        file_data = self.photo_before_file if photo_type == 'before' else self.photo_after_file
        filename = self.photo_before_filename if photo_type == 'before' else self.photo_after_filename
        if not file_data:
            raise UserError('Pilih file foto terlebih dahulu.')
        photo_b64 = file_data.decode('utf-8') if isinstance(file_data, bytes) else file_data
        fname = filename or ('foto_%s.jpg' % photo_type)
        mime_type = 'image/png' if fname.lower().endswith('.png') else ('image/webp' if fname.lower().endswith('.webp') else 'image/jpeg')
        cfg = self.env['laundry.sync.config'].get_active_config()
        data = cfg._call_apps_script(method='POST', payload={
            'action': 'upload_photo',
            'order_name': self.name,
            'photo_type': photo_type,
            'filename': fname,
            'mime_type': mime_type,
            'photo_base64': photo_b64,
        })
        drive_url = data.get('file_url', '')
        if photo_type == 'before':
            self.write({'drive_photo_before_url': drive_url, 'photo_before_file': False, 'photo_before_filename': False})
        else:
            self.write({'drive_photo_after_url': drive_url, 'photo_after_file': False, 'photo_after_filename': False})
        self._try_auto_sync()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': 'Foto Tersimpan di Drive!', 'message': data.get('file_name', fname), 'type': 'success', 'sticky': False},
        }

    def action_upload_photo_before(self):
        return self._upload_photo_to_drive('before')

    def action_upload_photo_after(self):
        return self._upload_photo_to_drive('after')

    @api.model
    def action_sync_all_from_dashboard(self):
        cfg = self.env['laundry.sync.config'].get_active_config()
        cfg.action_sync_all_data()
        return {'message': cfg.last_sync_message or 'Sinkronisasi berhasil.'}

    def action_start_washing(self):
        self.write({'state': 'washing'})
        self._record_audit('STATUS', 'Status diubah ke Proses Cuci')
        self._try_auto_sync()

    def action_start_drying(self):
        self.write({'state': 'drying'})
        self._record_audit('STATUS', 'Status diubah ke Pengeringan')
        self._try_auto_sync()

    def action_start_ironing(self):
        self.write({'state': 'ironing'})
        self._record_audit('STATUS', 'Status diubah ke Setrika & Packing')
        self._try_auto_sync()

    def action_mark_ready(self):
        for rec in self:
            rec.state = 'ready'
            if rec.locker_id:
                rec.locker_id.write({'status': 'occupied', 'current_order_id': rec.id})
        self._record_audit('STATUS', 'Status diubah ke Siap Ambil / Loker')
        self._try_auto_sync()

    def action_mark_done(self):
        for rec in self:
            rec.state = 'done'
            if rec.payment_status != 'paid':
                rec.payment_status = 'paid'
                rec.amount_paid = rec.amount_total
            if rec.locker_id and rec.locker_id.current_order_id == rec:
                rec.locker_id.write({'status': 'available', 'current_order_id': False})
        self._record_audit('STATUS', 'Order selesai & lunas')
        self._try_auto_sync()

    def action_cancel(self):
        for rec in self:
            rec.state = 'cancel'
            if rec.locker_id and rec.locker_id.current_order_id == rec:
                rec.locker_id.write({'status': 'available', 'current_order_id': False})
        self._record_audit('STATUS', 'Order dibatalkan')
        self._try_auto_sync()

    def action_reset_draft(self):
        self.write({'state': 'draft'})
        self._record_audit('STATUS', 'Order dikembalikan ke Draft')
        self._try_auto_sync()

    @api.model
    def get_dashboard_data(self, period='all'):
        now = fields.Datetime.now()
        domain = [('state', '!=', 'cancel')]
        if period == 'today':
            start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            domain.append(('order_date', '>=', start))
        elif period == '7d':
            domain.append(('order_date', '>=', now - timedelta(days=7)))
        elif period == '30d':
            domain.append(('order_date', '>=', now - timedelta(days=30)))

        orders = self.search(domain, order='order_date asc')
        all_orders_count = self.search_count([('state', '!=', 'cancel')])
        active_orders_count = self.search_count([('state', 'in', ('draft', 'washing', 'drying', 'ironing', 'ready'))])

        total_revenue = sum(orders.mapped('amount_total'))
        total_weight = round(sum(orders.mapped('total_weight')), 1)
        unpaid_amount = sum(max(0.0, o.amount_total - (o.amount_paid or 0.0)) for o in orders if o.payment_status != 'paid')
        paid_orders_count = len(orders.filtered(lambda o: o.payment_status == 'paid'))

        lockers = self.env['laundry.locker'].search([])
        available_lockers = len(lockers.filtered(lambda l: l.status == 'available'))
        occupied_lockers = len(lockers.filtered(lambda l: l.status == 'occupied'))
        total_services = self.env['laundry.service'].search_count([('active', '=', True)])
        total_customers = self.env['res.partner'].search_count([('is_company', '=', False)])
        cfg = self.env['laundry.sync.config'].get_active_config()
        cloud_connected = bool((cfg.webapp_url or DEFAULT_APPS_SCRIPT_URL or '').strip())

        daily_map = defaultdict(float)
        for o in orders:
            if o.order_date:
                daily_map[o.order_date.strftime('%Y-%m-%d')] += o.amount_total
        sorted_days = sorted(daily_map.keys())
        daily_labels = [d[8:10] + '/' + d[5:7] for d in sorted_days]
        daily_values = [round(daily_map[d], 0) for d in sorted_days]

        service_labels_map = {'kiloan': 'Laundry Kiloan', 'dry_clean': 'Dry Clean / Satuan', 'express': 'Express / Locker'}
        service_map = defaultdict(float)
        for o in orders:
            service_map[o.service_type] += o.amount_total
        service_keys = ['kiloan', 'dry_clean', 'express']

        state_labels_map = {'draft': 'Diterima', 'washing': 'Cuci', 'drying': 'Kering', 'ironing': 'Setrika', 'ready': 'Siap Ambil', 'done': 'Selesai'}
        state_keys = ['draft', 'washing', 'drying', 'ironing', 'ready', 'done']
        state_counts = defaultdict(int)
        for o in orders:
            state_counts[o.state] += 1

        pay_labels_map = {'qris': 'QRIS', 'cash': 'Tunai (Cash)', 'transfer': 'Transfer Bank'}
        pay_keys = ['qris', 'cash', 'transfer']
        pay_map = defaultdict(float)
        for o in orders:
            pay_map[o.payment_method or 'cash'] += o.amount_total

        recent_recs = self.search([('state', '!=', 'cancel')], order='order_date desc, id desc', limit=6)
        recent_orders = [{
            'id': o.id,
            'name': o.name,
            'customer': o.customer_id.name or '-',
            'service_type': service_labels_map.get(o.service_type, o.service_type),
            'weight': round(o.total_weight, 1),
            'amount': round(o.amount_total, 0),
            'state': state_labels_map.get(o.state, o.state),
            'payment_status': o.payment_status,
            'editor': o.last_editor_id.name if o.last_editor_id else self.env.user.name,
            'role': o.last_editor_role or '-',
            'date': o.order_date.strftime('%d/%m %H:%M') if o.order_date else '-',
        } for o in recent_recs]

        return {
            'current_user': {'name': self.env.user.name, 'login': self.env.user.login},
            'kpis': {
                'total_revenue': round(total_revenue, 0),
                'total_orders': len(orders),
                'all_orders_count': all_orders_count,
                'active_orders': active_orders_count,
                'total_weight': total_weight,
                'unpaid_amount': round(unpaid_amount, 0),
                'paid_orders': paid_orders_count,
                'available_lockers': available_lockers,
                'occupied_lockers': occupied_lockers,
                'total_lockers': len(lockers),
                'total_services': total_services,
                'total_customers': total_customers,
                'cloud_connected': cloud_connected,
            },
            'charts': {
                'daily_revenue': {'labels': daily_labels, 'values': daily_values},
                'service_breakdown': {'labels': [service_labels_map[k] for k in service_keys], 'values': [round(service_map[k], 0) for k in service_keys]},
                'state_breakdown': {'labels': [state_labels_map[k] for k in state_keys], 'values': [state_counts[k] for k in state_keys]},
                'payment_methods': {'labels': [pay_labels_map[k] for k in pay_keys], 'values': [round(pay_map[k], 0) for k in pay_keys]},
            },
            'recent_orders': recent_orders,
            'currency_symbol': self.env.company.currency_id.symbol or 'Rp',
        }


class LaundryOrderLine(models.Model):
    _name = 'laundry.order.line'
    _description = 'Detail Item Order Laundry'

    order_id = fields.Many2one('laundry.order', string='Order', required=True, ondelete='cascade')
    service_id = fields.Many2one('laundry.service', string='Layanan', required=True)
    unit = fields.Selection(related='service_id.unit', string='Satuan', store=True, readonly=True)
    qty = fields.Float(string='Berat / Qty', default=1.0, required=True)
    price_unit = fields.Float(string='Harga Satuan', required=True)
    currency_id = fields.Many2one(related='order_id.currency_id', store=True, readonly=True)
    subtotal = fields.Monetary(string='Subtotal', compute='_compute_subtotal', store=True, currency_field='currency_id')

    @api.onchange('service_id')
    def _onchange_service_id(self):
        if self.service_id:
            self.price_unit = self.service_id.price

    @api.depends('qty', 'price_unit')
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.qty * line.price_unit