import threading
import customtkinter as ctk
from src.audio_engine import DualAudioEngine
from src.app_router import (
    get_render_endpoints,
    get_active_audio_apps,
    route_app_to_endpoint,
    reset_all_app_routes,
    get_endpoint_volume_state,
    set_endpoint_volume,
    set_endpoint_mute,
)


class SonicBridgeApp(ctk.CTk):
    def __init__(self, on_minimize_to_tray=None):
        super().__init__()
        self.title("SonicBridge — Multi-Device Audio Router")
        self.geometry("780x740")
        self.minsize(720, 640)
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.on_minimize_to_tray = on_minimize_to_tray
        self.engine = DualAudioEngine()
        self.mirror_thread = None

        self.wasapi_outputs = []
        self.render_endpoints = []
        self.app_route_selections = {}
        self.device_mute_states = {}

        self._build_ui()
        self.refresh_all()

        if self.on_minimize_to_tray:
            self.protocol("WM_DELETE_WINDOW", self.on_minimize_to_tray)

    def _build_ui(self):
        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(14, 6))

        ctk.CTkLabel(
            header, text="SonicBridge", font=ctk.CTkFont(size=24, weight="bold")
        ).pack(side="left")

        ctk.CTkButton(
            header, text="Refresh Devices & Apps", width=175, command=self.refresh_all
        ).pack(side="right")

        # --- Card 1: Dual-Speaker Mirroring / Extension ---
        mirror_card = ctk.CTkFrame(self, corner_radius=12)
        mirror_card.pack(fill="x", padx=20, pady=6)

        ctk.CTkLabel(
            mirror_card,
            text="1. Dual-Speaker Mirroring (Extend Audio to Bluetooth + Onboard)",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(10, 2))

        ctk.CTkLabel(
            mirror_card,
            text="Mirrors audio sent to 'CABLE Input' to both outputs below with phase-aligned delay.",
            font=ctk.CTkFont(size=12),
            text_color="gray70",
        ).pack(anchor="w", padx=16, pady=(0, 8))

        grid = ctk.CTkFrame(mirror_card, fg_color="transparent")
        grid.pack(fill="x", padx=16, pady=2)
        grid.columnconfigure(1, weight=1)

        ctk.CTkLabel(grid, text="Onboard / Wired Output:").grid(row=0, column=0, sticky="w", pady=3, padx=(0, 10))
        self.wired_menu = ctk.CTkOptionMenu(grid, values=["Scanning..."])
        self.wired_menu.grid(row=0, column=1, sticky="ew", pady=3)

        ctk.CTkLabel(grid, text="Bluetooth / Secondary Output:").grid(row=1, column=0, sticky="w", pady=3, padx=(0, 10))
        self.bt_menu = ctk.CTkOptionMenu(grid, values=["Scanning..."])
        self.bt_menu.grid(row=1, column=1, sticky="ew", pady=3)

        # Latency Sync Slider
        sync_row = ctk.CTkFrame(mirror_card, fg_color="transparent")
        sync_row.pack(fill="x", padx=16, pady=(8, 2))

        self.delay_label = ctk.CTkLabel(sync_row, text="Bluetooth Sync Offset: 140 ms", width=200, anchor="w")
        self.delay_label.pack(side="left")

        self.delay_slider = ctk.CTkSlider(
            sync_row, from_=0, to=400, number_of_steps=80, command=self._on_delay_change
        )
        self.delay_slider.set(140)
        self.delay_slider.pack(side="left", fill="x", expand=True, padx=(10, 0))

        # Mirror Start/Stop Controls
        ctrl_row = ctk.CTkFrame(mirror_card, fg_color="transparent")
        ctrl_row.pack(fill="x", padx=16, pady=(6, 12))

        self.mirror_btn = ctk.CTkButton(
            ctrl_row,
            text="Start Dual Mirroring",
            fg_color="#1f6aa5",
            command=self.toggle_mirroring,
        )
        self.mirror_btn.pack(side="left")

        self.status_label = ctk.CTkLabel(
            ctrl_row, text="Status: Idle", text_color="gray75", font=ctk.CTkFont(size=12)
        )
        self.status_label.pack(side="left", padx=14)

        # --- Card 2: Independent Device Volume Mixer ---
        vol_card = ctk.CTkFrame(self, corner_radius=12)
        vol_card.pack(fill="x", padx=20, pady=6)

        ctk.CTkLabel(
            vol_card,
            text="2. Device Volume Mixer (Laptop & Bluetooth Speakers)",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(10, 6))

        self.devices_vol_frame = ctk.CTkFrame(vol_card, fg_color="transparent")
        self.devices_vol_frame.pack(fill="x", padx=16, pady=(0, 12))

        # --- Card 3: Per-Application Routing ---
        apps_card = ctk.CTkFrame(self, corner_radius=12)
        apps_card.pack(fill="both", expand=True, padx=20, pady=(6, 14))

        top_apps = ctk.CTkFrame(apps_card, fg_color="transparent")
        top_apps.pack(fill="x", padx=16, pady=(10, 4))

        ctk.CTkLabel(
            top_apps,
            text="3. Per-Application Audio Routing (Bifurcation)",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(side="left")

        ctk.CTkButton(
            top_apps,
            text="Reset All Apps",
            width=120,
            fg_color="gray30",
            hover_color="gray40",
            command=self._reset_routes,
        ).pack(side="right")

        self.apps_scroll = ctk.CTkScrollableFrame(apps_card, corner_radius=8)
        self.apps_scroll.pack(fill="both", expand=True, padx=16, pady=(4, 12))

    def _on_delay_change(self, val):
        ms = round(float(val))
        self.delay_label.configure(text=f"Bluetooth Sync Offset: {ms} ms")
        self.engine.set_delay_ms(ms)

    def refresh_all(self):
        # 1. Refresh WASAPI physical outputs
        all_wasapi = self.engine.list_wasapi_outputs()
        self.wasapi_outputs = [d for d in all_wasapi if "cable input" not in d["name"].lower()]

        if self.wasapi_outputs:
            names = [f"[{d['index']}] {d['name']}" for d in self.wasapi_outputs]
            self.wired_menu.configure(values=names)
            self.wired_menu.set(names[0])

            self.bt_menu.configure(values=names)
            self.bt_menu.set(names[1] if len(names) > 1 else names[0])
        else:
            self.wired_menu.configure(values=["No output devices found"])
            self.bt_menu.configure(values=["No output devices found"])

        # 2. Refresh MMDevice endpoints, volume mixer rows & active audio apps
        self.render_endpoints = get_render_endpoints()
        self._populate_device_volumes()
        self._populate_app_rows()

    def _populate_device_volumes(self):
        for widget in self.devices_vol_frame.winfo_children():
            widget.destroy()

        physical_eps = [ep for ep in self.render_endpoints if "cable input" not in ep["name"].lower()]
        if not physical_eps:
            ctk.CTkLabel(
                self.devices_vol_frame,
                text="No physical playback devices detected.",
                text_color="gray65",
            ).pack(pady=6)
            return

        for ep in physical_eps:
            ep_id = ep["id"]
            scalar, muted = get_endpoint_volume_state(ep_id)
            self.device_mute_states[ep_id] = muted
            pct = round(scalar * 100)

            row = ctk.CTkFrame(self.devices_vol_frame, fg_color="gray20", corner_radius=8)
            row.pack(fill="x", pady=3)

            name_lbl = ctk.CTkLabel(
                row,
                text=ep["name"],
                font=ctk.CTkFont(size=13, weight="bold"),
                width=240,
                anchor="w",
            )
            name_lbl.pack(side="left", padx=(12, 8), pady=7)

            pct_lbl = ctk.CTkLabel(row, text=f"{pct}%", width=44, anchor="e")
            pct_lbl.pack(side="right", padx=(4, 10))

            mute_btn = ctk.CTkButton(
                row,
                text="Muted" if muted else "Mute",
                width=64,
                height=26,
                fg_color="#b53838" if muted else "gray32",
                hover_color="#962d2d" if muted else "gray42",
            )
            mute_btn.configure(
                command=lambda eid=ep_id, btn=mute_btn: self._toggle_device_mute(eid, btn)
            )
            mute_btn.pack(side="right", padx=6)

            slider = ctk.CTkSlider(
                row,
                from_=0,
                to=100,
                number_of_steps=100,
                command=lambda val, eid=ep_id, lbl=pct_lbl: self._on_device_vol_change(eid, val, lbl),
            )
            slider.set(pct)
            slider.pack(side="left", fill="x", expand=True, padx=8)

    def _on_device_vol_change(self, endpoint_id: str, val: float, pct_label: ctk.CTkLabel):
        pct = round(float(val))
        pct_label.configure(text=f"{pct}%")
        set_endpoint_volume(endpoint_id, pct / 100.0)

    def _toggle_device_mute(self, endpoint_id: str, btn: ctk.CTkButton):
        new_state = not self.device_mute_states.get(endpoint_id, False)
        if set_endpoint_mute(endpoint_id, new_state):
            self.device_mute_states[endpoint_id] = new_state
            btn.configure(
                text="Muted" if new_state else "Mute",
                fg_color="#b53838" if new_state else "gray32",
                hover_color="#962d2d" if new_state else "gray42",
            )

    def _populate_app_rows(self):
        for widget in self.apps_scroll.winfo_children():
            widget.destroy()

        apps = get_active_audio_apps()
        if not apps:
            ctk.CTkLabel(
                self.apps_scroll,
                text="No active audio sessions detected. Start playing audio in Chrome, Edge, or Spotify and click Refresh.",
                text_color="gray65",
            ).pack(pady=24)
            return

        endpoint_labels = ["Windows Default"]
        for ep in self.render_endpoints:
            label = ep["name"]
            if "cable input" in label.lower():
                label = "CABLE Input (Mirror to Both Speakers)"
            endpoint_labels.append(label)

        for app in apps:
            exe = app["name"]
            row = ctk.CTkFrame(self.apps_scroll, fg_color="gray20", corner_radius=8)
            row.pack(fill="x", pady=4, padx=4)

            ctk.CTkLabel(
                row, text=exe, font=ctk.CTkFont(size=13, weight="bold"), anchor="w"
            ).pack(side="left", padx=12, pady=8)

            menu = ctk.CTkOptionMenu(
                row,
                values=endpoint_labels,
                width=310,
                command=lambda choice, app_exe=exe: self._on_app_route_selected(app_exe, choice),
            )
            current_choice = self.app_route_selections.get(exe, "Windows Default")
            if current_choice in endpoint_labels:
                menu.set(current_choice)
            menu.pack(side="right", padx=12, pady=8)

    def _on_app_route_selected(self, exe_name: str, choice: str):
        self.app_route_selections[exe_name] = choice
        if choice == "Windows Default":
            ok = route_app_to_endpoint(exe_name, None)
            self.status_label.configure(
                text=f"Status: Reset {exe_name} to Windows Default" if ok else f"Status: Failed to reset {exe_name}"
            )
            return

        target_id = None
        for ep in self.render_endpoints:
            if "cable input" in choice.lower() and "cable input" in ep["name"].lower():
                target_id = ep["id"]
                break
            if ep["name"] == choice:
                target_id = ep["id"]
                break

        ok = route_app_to_endpoint(exe_name, target_id)
        self.status_label.configure(
            text=f"Status: Routed {exe_name} -> {choice}" if ok else f"Status: Could not route {exe_name}"
        )

    def _reset_routes(self):
        reset_all_app_routes()
        self.app_route_selections.clear()
        self._populate_app_rows()
        self.status_label.configure(text="Status: Cleared all per-app overrides")

    def toggle_mirroring(self):
        if self.engine.running:
            self.engine.stop()
            self.mirror_btn.configure(text="Start Dual Mirroring", fg_color="#1f6aa5")
            self.status_label.configure(text="Status: Dual mirroring stopped")
            return

        if len(self.wasapi_outputs) < 2:
            self.status_label.configure(
                text="Status: Connect your Bluetooth speaker and click Refresh first",
                text_color="#f0a500",
            )
            return

        wired_sel = self.wired_menu.get()
        bt_sel = self.bt_menu.get()
        wired_idx = int(wired_sel.split("]")[0].lstrip("["))
        bt_idx = int(bt_sel.split("]")[0].lstrip("["))

        if wired_idx == bt_idx:
            self.status_label.configure(
                text="Status: Select two different output devices",
                text_color="#f0a500",
            )
            return

        self.mirror_thread = threading.Thread(
            target=self._run_mirror_worker, args=(wired_idx, bt_idx), daemon=True
        )
        self.mirror_thread.start()
        self.mirror_btn.configure(text="Stop Dual Mirroring", fg_color="#b53838")
        self.status_label.configure(text="Status: Mirroring CABLE Input -> Both Speakers", text_color="#4cc38a")

    def _run_mirror_worker(self, wired_idx: int, bt_idx: int):
        try:
            self.engine.start_mirroring("CABLE Input", wired_idx, bt_idx)
        except Exception as exc:
            self.after(
                0,
                lambda: self.status_label.configure(
                    text=f"Engine error: {exc}", text_color="#ff6b6b"
                ),
            )
            self.after(
                0,
                lambda: self.mirror_btn.configure(text="Start Dual Mirroring", fg_color="#1f6aa5"),
            )

    def shutdown(self):
        self.engine.stop()
        try:
            reset_all_app_routes()
        except Exception:
            pass
        self.destroy()