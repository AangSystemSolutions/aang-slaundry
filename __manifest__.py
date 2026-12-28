{
    'name': "Aang's Laundry & Express",
    'version': '20.0.4.0.0',
    'category': 'Services',
    'summary': 'Sistem Manajemen Laundry Kiloan, Dry Clean, Express Locker, Power BI, Audit Role & Sync Google Drive/Sheets',
    'description': """
        Modul ERP Custom untuk operasional Laundry Kiloan, Dry Clean, dan Express Locker.
        Dilengkapi Menu Launcher, Dashboard Analitik Power BI (Chart.js),
        Upload Foto ke Google Drive, Sync Google Sheets, tombol Edit/Save eksplisit,
        serta pencatatan User, Role, dan Audit Log setiap pengeditan.
    """,
    'author': "A'ang Syahroni",
    'depends': ['base', 'web'],
    'data': [
        'security/ir.access.csv',
        'data/laundry_data.xml',
        'data/laundry_sync_data.xml',
        'views/laundry_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'aang_laundry/static/src/css/laundry_dashboard.css',
            'aang_laundry/static/src/js/laundry_dashboard.js',
            'aang_laundry/static/src/xml/laundry_dashboard.xml',
        ],
    },
    'application': True,
    'installable': True,
    'license': 'LGPL-3',
}