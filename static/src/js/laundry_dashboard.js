/** @odoo-module **/

import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { useChart } from "@web/core/utils/chart_hook";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

export class LaundryDashboard extends Component {
    static template = "aang_laundry.Dashboard";
    props = useProps({
        ...standardActionServiceProps,
    });

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        const initialMode = this.props.action?.tag === "aang_laundry.analytics" ? "analytics" : "launcher";

        this.state = proxy({
            mode: initialMode,
            period: "all",
            loading: true,
            syncing: false,
            current_user: { name: "User", login: "" },
            kpis: {
                total_revenue: 0, total_orders: 0, all_orders_count: 0, active_orders: 0,
                total_weight: 0, unpaid_amount: 0, paid_orders: 0, available_lockers: 0,
                occupied_lockers: 0, total_lockers: 0, total_services: 0, total_customers: 0,
                cloud_connected: false, total_users: 0,
            },
            charts: {
                daily_revenue: { labels: [], values: [] },
                service_breakdown: { labels: [], values: [] },
                state_breakdown: { labels: [], values: [] },
                payment_methods: { labels: [], values: [] },
            },
            recent_orders: [],
            currency_symbol: "Rp",
        });

        this.revChart = useChart(() => {
            const dr = this.state.charts.daily_revenue;
            return {
                type: "line",
                data: {
                    labels: dr.labels.length ? [...dr.labels] : ["Belum ada data"],
                    datasets: [{
                        label: "Omzet Harian (Rp)", data: dr.values.length ? [...dr.values] : [0],
                        borderColor: "#6366f1", backgroundColor: "rgba(99, 102, 241, 0.16)",
                        borderWidth: 3, tension: 0.35, fill: true, pointBackgroundColor: "#ec4899", pointRadius: 5,
                    }],
                },
                options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true } } },
            };
        });

        this.serviceChart = useChart(() => {
            const sb = this.state.charts.service_breakdown;
            return {
                type: "doughnut",
                data: {
                    labels: [...sb.labels],
                    datasets: [{ data: [...sb.values], backgroundColor: ["#38bdf8", "#f472b6", "#a78bfa"], borderWidth: 2, borderColor: "#ffffff" }],
                },
                options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "bottom" } } },
            };
        });

        this.stateChart = useChart(() => {
            const st = this.state.charts.state_breakdown;
            return {
                type: "bar",
                data: {
                    labels: [...st.labels],
                    datasets: [{ label: "Jumlah Order", data: [...st.values], backgroundColor: ["#94a3b8", "#38bdf8", "#818cf8", "#c084fc", "#f59e0b", "#34d399"], borderRadius: 8 }],
                },
                options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } },
            };
        });

        this.payChart = useChart(() => {
            const pm = this.state.charts.payment_methods;
            return {
                type: "pie",
                data: {
                    labels: [...pm.labels],
                    datasets: [{ data: [...pm.values], backgroundColor: ["#ec4899", "#34d399", "#60a5fa"], borderWidth: 2, borderColor: "#ffffff" }],
                },
                options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "bottom" } } },
            };
        });

        onWillStart(async () => { await this.loadData(); });
    }

    get menuCards() {
        const k = this.state.kpis;
        return [
            { id: "users", name: "Users & Password", desc: "Kelola akun login, role staf, & edit password (lihat catatan password lama).", img: "/aang_laundry/static/src/img/menu_users.svg", badge: `${k.total_users || 0} Akun`, actionType: "window", xmlId: "aang_laundry.action_laundry_users" },
            { id: "orders", name: "Order Laundry", desc: "Buat transaksi, Edit/Save eksplisit, upload foto Drive, & cek riwayat role.", img: "/aang_laundry/static/src/img/menu_order.svg", badge: `${k.all_orders_count} Total Order`, actionType: "window", xmlId: "aang_laundry.action_laundry_order_list" },
            { id: "kanban", name: "Tracking Cucian (Kanban)", desc: "Pantau & geser status cucian secara real-time: Diterima hingga Siap Ambil.", img: "/aang_laundry/static/src/img/menu_kanban.svg", badge: `${k.active_orders} Sedang Proses`, actionType: "window", xmlId: "aang_laundry.action_laundry_order" },
            { id: "lockers", name: "Express Locker", desc: "Monitoring ketersediaan loker pengambilan mandiri secara otomatis.", img: "/aang_laundry/static/src/img/menu_locker.svg", badge: `${k.available_lockers}/${k.total_lockers} Tersedia`, actionType: "window", xmlId: "aang_laundry.action_laundry_locker" },
            { id: "analytics", name: "Analitik Power BI", desc: "Grafik omzet harian, performa layanan, metode bayar & filter periode.", img: "/aang_laundry/static/src/img/menu_analytics.svg", badge: "4 Grafik Live", actionType: "analytics" },
            { id: "services", name: "Master Layanan & Tarif", desc: "Atur paket Kiloan, Dry Clean, Express, harga & estimasi SLA.", img: "/aang_laundry/static/src/img/menu_service.svg", badge: `${k.total_services} Paket Aktif`, actionType: "window", xmlId: "aang_laundry.action_laundry_service" },
            { id: "customers", name: "Data Pelanggan", desc: "Database pelanggan dan nomor WhatsApp member laundry.", img: "/aang_laundry/static/src/img/menu_customer.svg", badge: `${k.total_customers} Pelanggan`, actionType: "window", xmlId: "aang_laundry.action_laundry_customers" },
            { id: "cloud_sync", name: "Google Drive & Sheets", desc: "Push semua data order, loker, tarif & audit log ke Google Sheets.", img: "/aang_laundry/static/src/img/menu_cloud.svg", badge: k.cloud_connected ? "Terhubung" : "Belum Disetel", actionType: "window", xmlId: "aang_laundry.action_laundry_sync_config" },
        ];
    }

    async loadData() {
        this.state.loading = true;
        try {
            const data = await this.orm.call("laundry.order", "get_dashboard_data", [this.state.period]);
            this.state.current_user = data.current_user || this.state.current_user;
            this.state.kpis = data.kpis;
            this.state.charts = data.charts;
            this.state.recent_orders = data.recent_orders;
            this.state.currency_symbol = data.currency_symbol || "Rp";
        } finally {
            this.state.loading = false;
        }
    }

    formatRupiah(value) {
        return "Rp " + new Intl.NumberFormat("id-ID").format(Math.round(Number(value || 0)));
    }

    async onMenuClick(card) {
        if (card.actionType === "analytics") {
            this.state.mode = "analytics";
            return;
        }
        await this.action.doAction(card.xmlId);
    }

    backToLauncher() { this.state.mode = "launcher"; }

    async openNewOrder() {
        await this.action.doAction({
            type: "ir.actions.act_window", name: "Buat Order Laundry Baru",
            res_model: "laundry.order", views: [[false, "form"]], target: "current",
        });
    }

    async openOrderForm(orderId) {
        await this.action.doAction({
            type: "ir.actions.act_window", name: "Detail Order Laundry",
            res_model: "laundry.order", res_id: orderId, views: [[false, "form"]], target: "current",
        });
    }

    async openNativePivot() { await this.action.doAction("aang_laundry.action_laundry_analytics"); }
    async setPeriod(period) { this.state.period = period; await this.loadData(); }
    async refreshDashboard() { await this.loadData(); this.notification.add("Data dashboard diperbarui.", { type: "info" }); }

    switchLogin() {
        window.location.href = "/web/login";
    }

    async syncAllToSheets() {
        this.state.syncing = true;
        try {
            const res = await this.orm.call("laundry.order", "action_sync_all_from_dashboard", []);
            this.notification.add(res.message || "Semua data tersinkron ke Google Sheets!", { type: "success" });
            await this.loadData();
        } finally {
            this.state.syncing = false;
        }
    }
}

registry.category("actions").add("aang_laundry.dashboard", LaundryDashboard);
registry.category("actions").add("aang_laundry.analytics", LaundryDashboard);