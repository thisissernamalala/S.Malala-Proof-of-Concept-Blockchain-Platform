import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import tkinter.font as tkfont
import pandas as pd
import random
import hashlib
import time
from datetime import datetime

# -----------------------
# Domain Model
# -----------------------

class Participant:
    """
    role: 'prosumer' or 'consumer'
    - prosumer: has energy (kWh) to sell, asks a price (ZAR/kWh)
    - consumer: wants demand_kwh to buy, offers a price (ZAR/kWh)
    bids[0] is the actor's price per kWh
    """
    def __init__(
        self,
        name,
        role,
        energy=0.0,
        budget=1000.0,
        location="Parklands, Cape Town",
        demand_kwh=0.0,
        price=None
    ):
        self.name = name
        self.role = role
        self.energy = float(energy) if role == 'prosumer' else 0.0
        self.demand_kwh = float(demand_kwh) if role == 'consumer' else 0.0
        self.budget = float(budget)
        self.bids = [float(price)] if price is not None else []
        self.location = location
        # short pseudo-ID
        self.id = hashlib.md5(f"{name}{location}{time.time()}".encode()).hexdigest()[:10]

    def __repr__(self):
        if self.role == 'prosumer':
            return f"<Prosumer {self.name}: supply={self.energy:.2f} kWh, ask={self.bids[0] if self.bids else None}>"
        return f"<Consumer {self.name}: demand={self.demand_kwh:.2f} kWh, bid={self.bids[0] if self.bids else None}>"


# -----------------------
# Simplified Blockchain Ledger
# -----------------------

ledger = []  # list of dict "blocks"

def verify_transaction(seller, buyer, energy, unit_price, prev_hash=None):
    """Validate roles, quantities, budgets, and chain link."""
    total_cost = unit_price * energy

    if energy <= 0 or unit_price < 0:
        return False, "Invalid values"
    if seller.role != 'prosumer' or buyer.role != 'consumer':
        return False, "Invalid roles"
    if seller.energy < energy:
        return False, "Seller lacks energy"
    if buyer.demand_kwh < energy:
        return False, "Buyer lacks demand"
    if buyer.budget < total_cost:
        return False, "Buyer lacks budget"

    # Chain linkage check: if prev_hash provided, must equal last block's hash
    if prev_hash is not None:
        if ledger:
            if prev_hash != ledger[-1]['hash']:
                return False, "Invalid previous hash link"
        else:
            return False, "Unexpected prev_hash for genesis"

    return True, "Transaction valid"


# -----------------------
# Coordinator (Simulation Engine)
# -----------------------

class Coordinator:
    def __init__(self, participants, scale_factor=1, on_update=None):
        self.participants = participants
        self.scale_factor = scale_factor
        self.on_update = on_update

        self.time_step = 0      # hour counter
        self.block_height = 0   # chain height

        # metrics that the GUI will show
        self.metrics = {
            'tariff': 3.00,           # assumed reference tariff (ZAR/kWh)
            'energy_traded': 0.0,     # cumulative kWh traded P2P
            'total_revenue': 0.0,     # cumulative ZAR paid to prosumers
            'cost_savings': 0.0,      # cumulative ZAR saved vs tariff
            'transaction_count': 0,   # total number of matched trades
            'avg_price': 0.0,         # weighted avg market-clearing price
            'efficiency_ratio': 0.0   # savings / (tariff * traded)
        }

        self.history = pd.DataFrame(columns=[
            'time', 'hour_energy_traded', 'hour_revenue', 'hour_savings',
            'hour_transactions', 'hour_avg_price', 'cumu_energy_traded',
            'cumu_revenue', 'cumu_savings', 'cumu_transactions'
        ])

        # Create a genesis block
        self._create_genesis()

    def _create_genesis(self):
        genesis_hash = hashlib.md5("genesis".encode()).hexdigest()
        block = {
            'block_height': self.block_height,
            'time': self.time_step,
            'seller_id': None,
            'buyer_id': None,
            'energy_kwh': 0.0,
            'unit_price': 0.0,
            'total_cost': 0.0,
            'prev_hash': None,
            'hash': genesis_hash
        }
        ledger.append(block)
        self.block_height += 1

    def predict_supply_and_demand(self, hour=None):
        """Simple hour-based stochastic model for supply (prosumer) and demand (consumer)."""
        hour = hour if hour is not None else (self.time_step % 24)

        # Solar pattern: strong daytime, weak night; weather factor varies
        base_solar = 60.0 if 8 <= hour <= 16 else 15.0
        weather_factor = 0.9 if 0 <= hour < 12 else 1.1

        for p in self.participants:
            if p.role == 'prosumer':
                # available surplus to sell
                p.energy = max(
                    0.0,
                    (base_solar * weather_factor + random.uniform(-5, 5)) * self.scale_factor
                )
                # Ensure a price exists (ask)
                if not p.bids:
                    # seller's ask in realistic local-ish range
                    p.bids = [random.uniform(2.00, 3.20)]  # ZAR/kWh
            else:
                # Load pattern: higher morning/evening
                base_demand = 8.0 if hour in range(6, 10) or hour in range(18, 22) else 4.0
                p.demand_kwh = max(
                    0.0,
                    (base_demand + random.uniform(-1, 2)) * self.scale_factor
                )
                if not p.bids:
                    # buyer's bid (what they are willing to pay)
                    p.bids = [random.uniform(2.20, 3.50)]  # ZAR/kWh

    def iterative_double_auction(self):
        """
        Match cheapest sellers to highest bidders.
        Partial fills allowed.
        Each successful match is turned into a "block" in our ledger.
        """
        offers = [
            p for p in self.participants
            if p.role == 'prosumer' and p.energy > 0 and p.bids
        ]
        bids = [
            p for p in self.participants
            if p.role == 'consumer' and p.demand_kwh > 0 and p.bids and p.budget > 0
        ]

        if not offers or not bids:
            with open('trading_log.txt', 'a') as f:
                f.write(
                    f"t={self.time_step}: No trades "
                    f"(offers={len(offers)}, bids={len(bids)})\n"
                )
            return 0, 0.0, 0.0, 0.0  # trades, energy_this_hour, revenue_this_hour, savings_this_hour

        transactions_this_hour = 0
        energy_this_hour = 0.0
        revenue_this_hour = 0.0
        savings_this_hour = 0.0

        prev_hash = ledger[-1]['hash'] if ledger else None

        # up to 3 "rounds"
        for rnd in range(3):
            active_offers = [o for o in offers if o.energy > 0 and o.bids]
            active_bids = [b for b in bids if b.demand_kwh > 0 and b.budget > 0 and b.bids]

            if not active_offers or not active_bids:
                break

            # sort sellers by lowest ask, buyers by highest bid
            active_offers.sort(key=lambda x: x.bids[0])
            active_bids.sort(key=lambda x: x.bids[0], reverse=True)

            i, j = 0, 0
            while i < len(active_offers) and j < len(active_bids):
                seller = active_offers[i]
                buyer = active_bids[j]
                ask = seller.bids[0]
                bid = buyer.bids[0]

                if ask <= bid:
                    # limit per trade
                    qty = min(
                        seller.energy,
                        buyer.demand_kwh,
                        15.0 * self.scale_factor
                    )
                    if qty <= 0:
                        if seller.energy <= 0:
                            i += 1
                        if buyer.demand_kwh <= 0 or buyer.budget <= 0:
                            j += 1
                        continue

                    # midpoint pricing, slightly nudged by supply/demand ratio
                    sd_ratio = max(0.1, len(active_offers) / max(1, len(active_bids)))
                    unit_price = ((ask + bid) / 2.0) * (1 + 0.1 * (1 - sd_ratio))
                    total_cost = unit_price * qty

                    is_valid, msg = verify_transaction(
                        seller, buyer, qty, unit_price, prev_hash
                    )
                    with open('trading_log.txt', 'a') as f:
                        f.write(
                            f"t={self.time_step}, r={rnd}: "
                            f"Try {seller.name}->{buyer.name} "
                            f"{qty:.2f} kWh @ R{unit_price:.2f}/kWh "
                            f"({msg})\n"
                        )

                    if is_valid:
                        # build new block
                        current_hash = hashlib.md5(
                            f"{self.block_height}{seller.id}{buyer.id}{qty}{unit_price}{prev_hash}".encode()
                        ).hexdigest()

                        ledger.append({
                            'block_height': self.block_height,
                            'time': self.time_step,
                            'seller_id': seller.id,
                            'buyer_id': buyer.id,
                            'energy_kwh': qty,
                            'unit_price': unit_price,
                            'total_cost': total_cost,
                            'prev_hash': prev_hash,
                            'hash': current_hash
                        })
                        self.block_height += 1
                        prev_hash = current_hash

                        # settle balances
                        seller.energy -= qty
                        seller.budget += total_cost
                        buyer.budget -= total_cost
                        buyer.demand_kwh = max(0.0, buyer.demand_kwh - qty)

                        # basic adaptive pricing
                        buyer.bids[0] = max(0.0, buyer.bids[0] * 0.95)
                        seller.bids[0] = seller.bids[0] * 1.05

                        # update hourly and cumulative metrics
                        energy_this_hour += qty
                        revenue_this_hour += total_cost
                        savings_this_hour += (self.metrics['tariff'] - unit_price) * qty
                        transactions_this_hour += 1

                        self.metrics['energy_traded'] += qty
                        self.metrics['total_revenue'] += total_cost
                        self.metrics['cost_savings'] += (self.metrics['tariff'] - unit_price) * qty
                        self.metrics['transaction_count'] += 1

                        # move pointers if someone is "done"
                        if seller.energy <= 0:
                            i += 1
                        if buyer.demand_kwh <= 0 or buyer.budget <= 0:
                            j += 1
                        continue

                # no deal, advance through lists
                if ask > bid:
                    j += 1
                else:
                    i += 1

        # Finalize avg price & efficiency
        if self.metrics['energy_traded'] > 0:
            self.metrics['avg_price'] = (
                self.metrics['total_revenue'] / self.metrics['energy_traded']
            )
            denom = self.metrics['tariff'] * self.metrics['energy_traded']
            self.metrics['efficiency_ratio'] = (
                (self.metrics['cost_savings'] / denom) if denom > 0 else 0.0
            )
        else:
            self.metrics['avg_price'] = 0.0
            self.metrics['efficiency_ratio'] = 0.0

        return transactions_this_hour, energy_this_hour, revenue_this_hour, savings_this_hour

    def update_market(self):
        """Advance one hour: generate supply/demand, run auction, record summary, and notify GUI."""
        try:
            hour_before = self.time_step % 24
            self.predict_supply_and_demand(hour_before)

            trades, e_hour, rev_hour, sav_hour = self.iterative_double_auction()

            # record hourly snapshot for CSV/export
            row = {
                'time': self.time_step,
                'hour_energy_traded': e_hour,
                'hour_revenue': rev_hour,
                'hour_savings': sav_hour,
                'hour_transactions': trades,
                'hour_avg_price': (rev_hour / e_hour) if e_hour > 0 else 0.0,
                'cumu_energy_traded': self.metrics['energy_traded'],
                'cumu_revenue': self.metrics['total_revenue'],
                'cumu_savings': self.metrics['cost_savings'],
                'cumu_transactions': self.metrics['transaction_count']
            }
            self.history.loc[len(self.history)] = row

            with open('trading_log.txt', 'a') as f:
                f.write(
                    f"t={self.time_step}: HOUR_DONE trades={trades}, "
                    f"energy={e_hour:.2f} kWh, "
                    f"rev=R{rev_hour:.2f}, "
                    f"savings=R{sav_hour:.2f}\n"
                )

            self.time_step += 1

            if callable(self.on_update):
                self.on_update()

        except Exception as e:
            with open('error_log.txt', 'a') as f:
                f.write(f"Error at timestep {self.time_step}: {str(e)}\n")
            messagebox.showerror("Simulation Error", str(e))

    def run_hours(self, n=1):
        for _ in range(max(1, int(n))):
            self.update_market()

    def reset_metrics(self):
        # reset running totals (not tariff etc.)
        self.metrics.update({
            'energy_traded': 0.0,
            'total_revenue': 0.0,
            'cost_savings': 0.0,
            'transaction_count': 0,
            'avg_price': 0.0,
            'efficiency_ratio': 0.0
        })
        self.history = self.history.iloc[0:0]

    def export_history_csv(self, path):
        try:
            self.history.to_csv(path, index=False)
            return True, f"Saved history to {path}"
        except Exception as e:
            return False, str(e)

    def export_ledger_csv(self, path):
        try:
            if not ledger:
                return False, "Ledger empty"
            df = pd.DataFrame(ledger)
            df.to_csv(path, index=False)
            return True, f"Saved ledger to {path}"
        except Exception as e:
            return False, str(e)


# -----------------------
# Modernised GUI (light theme with blue accents)
# -----------------------

class EnergyTradingGUI:
    def __init__(self, root, coordinator: Coordinator):
        self.root = root
        self.coordinator = coordinator

        # -----------------------
        # COLOR SYSTEM / THEME
        # -----------------------
        self.bg_app = "#f8fafc"            # overall background (light gray/blue tint)
        self.bg_toolbar = "#ffffff"        # toolbar / card headers background
        self.bg_card = "#ffffff"           # card body background
        self.metrics_bg = "#eff6ff"        # soft blue bar at bottom
        self.border_color = "#d1d5db"      # gray border/accent line
        self.text_primary = "#1e293b"      # dark navy-ish text
        self.text_secondary = "#475569"    # softer gray/blue text
        self.accent_blue = "#2563eb"       # main accent blue
        self.accent_blue_hover = "#1e40af" # darker blue for hover

        # -----------------------
        # FONTS
        # -----------------------
        self._zoom = 1.0
        self.font_heading = tkfont.Font(family="Segoe UI", size=14, weight="bold")
        self.font_body = tkfont.Font(family="Segoe UI", size=12)
        self.font_status = tkfont.Font(family="Segoe UI", size=12)

        # -----------------------
        # STYLING (ttk Style)
        # -----------------------
        self.style = ttk.Style(self.root)
        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass

        self._setup_styles()

        # -----------------------
        # ROOT CONFIG
        # -----------------------
        self.root.title("P2P Energy Trading – Research Prototype (Serna Malala)")
        self.root.geometry("1320x800")
        self.root.minsize(1200, 720)
        self.root.configure(bg=self.bg_app)

        # High-level container frame for everything
        self.container = ttk.Frame(self.root, style="App.TFrame", padding=(16, 16, 16, 16))
        self.container.pack(fill="both", expand=True)

        # -----------------------
        # TOP TOOLBAR
        # -----------------------
        self.toolbar = ttk.Frame(self.container, style="Toolbar.TFrame", padding=(12, 12))
        self.toolbar.pack(side="top", fill="x", pady=(0, 12))

        ttk.Button(
            self.toolbar, text="Next Hour",
            style="Blue.TButton",
            command=self.coordinator.update_market
        ).pack(side=tk.LEFT, padx=(0, 8), pady=4)

        ttk.Button(
            self.toolbar, text="Run 6 Hours",
            style="Blue.TButton",
            command=lambda: self.coordinator.run_hours(6)
        ).pack(side=tk.LEFT, padx=8, pady=4)

        ttk.Button(
            self.toolbar, text="Run 24 Hours",
            style="Blue.TButton",
            command=lambda: self.coordinator.run_hours(24)
        ).pack(side=tk.LEFT, padx=8, pady=4)

        ttk.Button(
            self.toolbar, text="Scale Up (x2)",
            style="Blue.TButton",
            command=lambda: self.scale_up(2)
        ).pack(side=tk.LEFT, padx=(24, 8), pady=4)

        ttk.Button(
            self.toolbar, text="Reset Metrics",
            style="Blue.TButton",
            command=self.reset_metrics
        ).pack(side=tk.LEFT, padx=8, pady=4)

        ttk.Button(
            self.toolbar, text="Quick Report",
            style="Blue.TButton",
            command=self.quick_report
        ).pack(side=tk.LEFT, padx=(24, 8), pady=4)

        ttk.Button(
            self.toolbar, text="Export History CSV",
            style="Blue.TButton",
            command=self.export_history
        ).pack(side=tk.LEFT, padx=(24, 8), pady=4)

        ttk.Button(
            self.toolbar, text="Export Ledger CSV",
            style="Blue.TButton",
            command=self.export_ledger
        ).pack(side=tk.LEFT, padx=8, pady=4)

        # -----------------------
        # PARTICIPANTS CARD
        # -----------------------
        self.part_card = ttk.Frame(self.container, style="Card.TFrame")
        self.part_card.pack(side="top", fill="x", pady=(0, 16))

        # Header with accent bar
        part_header = ttk.Frame(self.part_card, style="Header.TFrame")
        part_header.pack(side="top", fill="x")
        ttk.Frame(part_header, style="HeaderAccent.TFrame", width=4).pack(
            side="left", fill="y"
        )
        ttk.Label(
            part_header,
            text="Community Members",
            style="Header.TLabel",
            padding=(8, 8)
        ).pack(side="left")

        # Body (treeview + scrollbar)
        part_body = ttk.Frame(self.part_card, style="Body.TFrame", padding=(12, 8, 12, 12))
        part_body.pack(side="top", fill="x")

        self.part_tree = ttk.Treeview(
            part_body,
            columns=("role", "supply_demand", "price", "budget", "id"),
            show="headings",
            height=8,
            style="Custom.Treeview",
            selectmode="browse"
        )
        self.part_tree.heading("role", text="Role")
        self.part_tree.heading("supply_demand", text="Supply / Demand (kWh)")
        self.part_tree.heading("price", text="Bid / Ask (R/kWh)")
        self.part_tree.heading("budget", text="Budget (R)")
        self.part_tree.heading("id", text="ID")

        self.part_tree.column("role",            width=110, anchor="center")
        self.part_tree.column("supply_demand",   width=200, anchor="e")
        self.part_tree.column("price",           width=170, anchor="e")
        self.part_tree.column("budget",          width=150, anchor="e")
        self.part_tree.column("id",              width=200, anchor="w")

        part_scroll = ttk.Scrollbar(
            part_body,
            orient=tk.VERTICAL,
            command=self.part_tree.yview
        )
        self.part_tree.configure(yscroll=part_scroll.set)

        self.part_tree.pack(side=tk.LEFT, fill="x", expand=True)
        part_scroll.pack(side=tk.LEFT, fill=tk.Y, padx=(8, 0))

        # -----------------------
        # LEDGER CARD
        # -----------------------
        self.ledger_card = ttk.Frame(self.container, style="Card.TFrame")
        self.ledger_card.pack(side="top", fill="both", expand=True, pady=(0, 16))

        ledger_header = ttk.Frame(self.ledger_card, style="Header.TFrame")
        ledger_header.pack(side="top", fill="x")
        ttk.Frame(ledger_header, style="HeaderAccent.TFrame", width=4).pack(
            side="left", fill="y"
        )
        ttk.Label(
            ledger_header,
            text="Trade Ledger (last 20 blocks)",
            style="Header.TLabel",
            padding=(8, 8)
        ).pack(side="left")

        ledger_body = ttk.Frame(self.ledger_card, style="Body.TFrame", padding=(12, 8, 12, 12))
        ledger_body.pack(side="top", fill="both", expand=True)

        self.ledger_tree = ttk.Treeview(
            ledger_body,
            columns=("height", "time", "seller", "buyer", "kwh", "unit", "total", "hash"),
            show="headings",
            height=10,
            style="Custom.Treeview",
            selectmode="browse"
        )

        # Headings and columns
        columns_setup = [
            ("height", "Block", 70, "center"),
            ("time", "t", 70, "center"),
            ("seller", "Seller (ID)", 180, "w"),
            ("buyer", "Buyer (ID)", 180, "w"),
            ("kwh", "kWh", 100, "e"),
            ("unit", "Unit (R/kWh)", 160, "e"),
            ("total", "Total (R)", 160, "e"),
            ("hash", "Hash (…10)", 200, "w"),
        ]
        for col, text, w, anchor in columns_setup:
            self.ledger_tree.heading(col, text=text)
            self.ledger_tree.column(col, width=w, anchor=anchor)

        ledger_scroll = ttk.Scrollbar(
            ledger_body,
            orient=tk.VERTICAL,
            command=self.ledger_tree.yview
        )
        self.ledger_tree.configure(yscroll=ledger_scroll.set)

        self.ledger_tree.pack(side=tk.LEFT, fill="both", expand=True)
        ledger_scroll.pack(side=tk.LEFT, fill=tk.Y, padx=(8, 0))

        # -----------------------
        # METRICS BAR
        # -----------------------
        self.metrics_var = tk.StringVar(value="")
        self.metrics_bar = ttk.Label(
            self.container,
            textvariable=self.metrics_var,
            style="Metrics.TLabel",
            anchor="w"
        )
        self.metrics_bar.pack(side="top", fill="x")

        # -----------------------
        # KEYBOARD SHORTCUTS (Zoom)
        # -----------------------
        self.root.bind("<Control-plus>",       self._zoom_in)
        self.root.bind("<Control-KP_Add>",     self._zoom_in)     # numpad +
        self.root.bind("<Control-=>",          self._zoom_in)     # Ctrl+=
        self.root.bind("<Control-minus>",      self._zoom_out)
        self.root.bind("<Control-KP_Subtract>",self._zoom_out)    # numpad -
        self.root.bind("<Control-0>",          self._zoom_reset)

        # Apply initial sizing and render data
        self._apply_zoom()
        self.update_display()


    # -----------------------
    # STYLE SETUP
    # -----------------------

    def _setup_styles(self):
        # App background
        self.style.configure(
            "App.TFrame",
            background=self.bg_app
        )

        # Toolbar frame
        self.style.configure(
            "Toolbar.TFrame",
            background=self.bg_toolbar,
            relief="solid",
            borderwidth=1
        )

        # Card frames
        self.style.configure(
            "Card.TFrame",
            background=self.bg_card,
            relief="solid",
            borderwidth=1
        )

        # Header frame in cards
        self.style.configure(
            "Header.TFrame",
            background=self.bg_toolbar
        )

        # Accent bar in headers
        self.style.configure(
            "HeaderAccent.TFrame",
            background=self.accent_blue
        )

        # Header label text
        self.style.configure(
            "Header.TLabel",
            background=self.bg_toolbar,
            foreground=self.text_primary,
            font=self.font_heading
        )

        # Body frame in cards
        self.style.configure(
            "Body.TFrame",
            background=self.bg_card
        )
        self.style.configure(
            "Body.TLabel",
            background=self.bg_card,
            foreground=self.text_secondary,
            font=self.font_body
        )

        # Blue action buttons
        self.style.configure(
            "Blue.TButton",
            background=self.accent_blue,
            foreground="#ffffff",
            font=self.font_body,
            padding=(12, 8),
            borderwidth=0,
            focusthickness=0
        )
        self.style.map(
            "Blue.TButton",
            background=[("active", self.accent_blue_hover),
                        ("pressed", self.accent_blue_hover)],
            foreground=[("active", "#ffffff"),
                        ("pressed", "#ffffff")]
        )

        # Treeview (tables)
        self.style.configure(
            "Custom.Treeview",
            background=self.bg_card,
            fieldbackground=self.bg_card,
            foreground=self.text_primary,
            bordercolor=self.border_color,
            borderwidth=1,
            rowheight=30,
            font=self.font_body
        )
        self.style.configure(
            "Custom.Treeview.Heading",
            background=self.bg_toolbar,
            foreground=self.text_primary,
            bordercolor=self.border_color,
            borderwidth=1,
            font=self.font_heading
        )
        self.style.map(
            "Custom.Treeview.Heading",
            background=[("active", self.bg_toolbar),
                        ("pressed", self.bg_toolbar)]
        )

        # Metrics bar (bottom strip)
        self.style.configure(
            "Metrics.TLabel",
            background=self.metrics_bg,
            foreground=self.text_primary,
            font=self.font_status,
            padding=(12, 8)
        )


    # -----------------------
    # ZOOM HANDLING
    # -----------------------

    def _apply_zoom(self):
        """Scale fonts, row heights, and column widths based on self._zoom."""
        size_body    = int(12 * self._zoom)
        size_heading = int(14 * self._zoom)
        size_status  = int(12 * self._zoom)

        self.font_body.configure(size=size_body)
        self.font_heading.configure(size=size_heading)
        self.font_status.configure(size=size_status)

        new_row_h = max(26, int(size_body * 2.0))

        # Update style with new font sizes / paddings
        self.style.configure("Custom.Treeview",
                             rowheight=new_row_h,
                             font=self.font_body)
        self.style.configure("Custom.Treeview.Heading",
                             font=self.font_heading)
        self.style.configure("Blue.TButton",
                             font=self.font_body,
                             padding=(max(10, int(12*self._zoom)),
                                      max(6, int(8*self._zoom))))
        self.style.configure("Header.TLabel",
                             font=self.font_heading)
        self.style.configure("Metrics.TLabel",
                             font=self.font_status)

        # Optional: widen columns slightly with zoom
        def scale_width(w):
            return int(w * (0.9 + 0.1 * self._zoom))

        # Participant table
        self.part_tree.column("role",            width=scale_width(110))
        self.part_tree.column("supply_demand",   width=scale_width(200))
        self.part_tree.column("price",           width=scale_width(170))
        self.part_tree.column("budget",          width=scale_width(150))
        self.part_tree.column("id",              width=scale_width(200))

        # Ledger table
        self.ledger_tree.column("height", width=scale_width(70))
        self.ledger_tree.column("time",   width=scale_width(70))
        self.ledger_tree.column("seller", width=scale_width(180))
        self.ledger_tree.column("buyer",  width=scale_width(180))
        self.ledger_tree.column("kwh",    width=scale_width(100))
        self.ledger_tree.column("unit",   width=scale_width(160))
        self.ledger_tree.column("total",  width=scale_width(160))
        self.ledger_tree.column("hash",   width=scale_width(200))

    def _zoom_in(self, *_):
        self._zoom = min(1.8, self._zoom + 0.1)
        self._apply_zoom()

    def _zoom_out(self, *_):
        self._zoom = max(0.8, self._zoom - 0.1)
        self._apply_zoom()

    def _zoom_reset(self, *_):
        self._zoom = 1.0
        self._apply_zoom()


    # -----------------------
    # ACTION BUTTON CALLBACKS
    # -----------------------

    def quick_report(self):
        """Generate a human-readable summary text file."""
        try:
            m = self.coordinator.metrics
            lines = []
            lines.append("=== QUICK REPORT ===")
            # Hours run = number of HOUR_DONE lines in log
            try:
                hours_run = sum(1 for l in open("trading_log.txt") if "HOUR_DONE" in l)
            except Exception:
                hours_run = 0
            lines.append(f"HOURS_RUN: {hours_run}")
            lines.append(f"CUMU_ENERGY_KWH: {m.get('energy_traded'):.2f}")
            lines.append(f"CUMU_TRANSACTIONS: {m.get('transaction_count')}")
            lines.append(f"CUMU_SAVINGS_R: {m.get('cost_savings'):.2f}")
            lines.append(f"TOTAL_REVENUE_R: {m.get('total_revenue'):.2f}")
            lines.append(f"AVG_PRICE_R_PER_KWH: {m.get('avg_price'):.2f}")
            lines.append(f"PER_TRADE_CAP_KWH: {15 * self.coordinator.scale_factor:.2f}")
            lines.append(f"PARTICIPANTS: {len(self.coordinator.participants)}")

            # first matching trade line in log
            try:
                ex_line = next(l for l in open("trading_log.txt") if "kWh @ R" in l)
                lines.append("EXAMPLE_TRADE_LINE: " + ex_line.strip())
            except StopIteration:
                lines.append("EXAMPLE_TRADE_LINE: (none yet)")

            try:
                hour_lines = [
                    l.strip()
                    for l in open("trading_log.txt")
                    if "HOUR_DONE" in l
                ][:2]
                if hour_lines:
                    lines.append("HOUR_DONE_EXAMPLES: " + " | ".join(hour_lines))
                else:
                    lines.append("HOUR_DONE_EXAMPLES: (none yet)")
            except Exception:
                lines.append("HOUR_DONE_EXAMPLES: (error reading log)")

            # Ledger stats
            lines.append(f"LEDGER_LEN_INCL_GENESIS: {len(ledger)}")
            trade_blocks = [b for b in ledger if b.get("unit_price") is not None]
            if trade_blocks:
                prices = [b["unit_price"] for b in trade_blocks]
                lines.append(
                    f"MIN_MAX_PRICE_R_PER_KWH: {min(prices):.2f}, {max(prices):.2f}"
                )
                b = trade_blocks[0]
                lines.append(
                    f"LEDGER_BLOCK_EXAMPLE: energy_kwh={b['energy_kwh']:.2f}, "
                    f"unit_price={b['unit_price']:.2f}, total_cost=R{b['total_cost']:.2f}"
                )
            else:
                lines.append("MIN_MAX_PRICE_R_PER_KWH: (no trades yet)")

            with open("quick_report.txt", "w") as f:
                f.write("\n".join(lines))

            messagebox.showinfo("Quick Report", "Saved quick_report.txt next to your script.")
        except Exception as e:
            messagebox.showerror("Quick Report Error", str(e))

    def scale_up(self, factor):
        """
        Add more participants and increase scale_factor to simulate
        a larger community (stress test).
        """
        new_participants = []
        for i in range(10 * factor):
            if i % 2 == 0:
                p = Participant(
                    f"ExtraProsumer_{i}", "prosumer",
                    energy=random.uniform(10, 40),
                    budget=1000.0,
                    price=random.uniform(2.00, 3.20)
                )
            else:
                p = Participant(
                    f"ExtraConsumer_{i}", "consumer",
                    budget=1200.0,
                    demand_kwh=random.uniform(5, 20),
                    price=random.uniform(2.20, 3.50)
                )
            new_participants.append(p)

        self.coordinator.participants.extend(new_participants)
        self.coordinator.scale_factor *= factor

        with open('trading_log.txt', 'a') as f:
            f.write(
                f"t={self.coordinator.time_step}: Scaled to "
                f"{len(self.coordinator.participants)} participants, "
                f"factor x{self.coordinator.scale_factor}\n"
            )

        self.update_display()

    def reset_metrics(self):
        self.coordinator.reset_metrics()
        with open('trading_log.txt', 'a') as f:
            f.write(f"t={self.coordinator.time_step}: Metrics reset\n")
        self.update_display()

    def export_history(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            title="Save History CSV"
        )
        if not path:
            return
        ok, msg = self.coordinator.export_history_csv(path)
        messagebox.showinfo("Export History", msg if ok else f"Failed: {msg}")

    def export_ledger(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            title="Save Ledger CSV"
        )
        if not path:
            return
        ok, msg = self.coordinator.export_ledger_csv(path)
        messagebox.showinfo("Export Ledger", msg if ok else f"Failed: {msg}")

    # -----------------------
    # RENDER / REFRESH
    # -----------------------

    def update_display(self):
        # Participants table
        for i in self.part_tree.get_children():
            self.part_tree.delete(i)

        for p in self.coordinator.participants:
            supply_demand = p.energy if p.role == 'prosumer' else p.demand_kwh
            price = (p.bids[0] if p.bids else 0.0)
            self.part_tree.insert(
                "",
                tk.END,
                values=(
                    p.role.capitalize(),
                    f"{supply_demand:,.1f}",
                    f"{price:,.2f}",
                    f"{p.budget:,.2f}",
                    p.id
                ),
                text=p.name  # not shown by 'headings', but stored
            )

        # Ledger table (last 20 blocks)
        for i in self.ledger_tree.get_children():
            self.ledger_tree.delete(i)

        show = ledger[-20:] if len(ledger) > 20 else ledger
        for b in show:
            if b['seller_id'] is None and b['buyer_id'] is None:
                # genesis block, no trade
                self.ledger_tree.insert(
                    "",
                    tk.END,
                    values=(
                        b['block_height'],
                        b['time'],
                        "-",
                        "-",
                        "0.00",
                        "0.00",
                        "0.00",
                        b['hash'][:10]
                    )
                )
            else:
                self.ledger_tree.insert(
                    "",
                    tk.END,
                    values=(
                        b['block_height'],
                        b['time'],
                        b['seller_id'],
                        b['buyer_id'],
                        f"{b['energy_kwh']:.2f}",
                        f"{b['unit_price']:.2f}",
                        f"{b['total_cost']:.2f}",
                        b['hash'][:10]
                    )
                )

        # Metrics strip text
        m = self.coordinator.metrics
        self.metrics_var.set(
            f"Hour {self.coordinator.time_step}  •  "
            f"Energy traded: {m['energy_traded']:.2f} kWh  •  "
            f"Revenue to sellers: R{m['total_revenue']:.2f}  •  "
            f"Consumer savings: R{m['cost_savings']:.2f} "
            f"(vs tariff R{m['tariff']:.2f}/kWh)  •  "
            f"Trades: {m['transaction_count']}  •  "
            f"Avg price: R{m['avg_price']:.2f}/kWh  •  "
            f"Efficiency: {m['efficiency_ratio']:.2%}  •  "
            f"Scale: x{self.coordinator.scale_factor}"
        )


# -----------------------
# Bootstrap
# -----------------------

def build_initial_participants():
    ppl = [
        Participant(
            "Alice",
            "prosumer",
            energy=50,
            budget=1000,
            location="Parklands, Cape Town",
            price=random.uniform(2.00, 3.20)
        ),
        Participant(
            "Bob",
            "prosumer",
            energy=30,
            budget=1000,
            location="Parklands, Cape Town",
            price=random.uniform(2.00, 3.20)
        ),
        Participant(
            "Charlie",
            "consumer",
            budget=1500,
            location="Parklands, Cape Town",
            demand_kwh=12,
            price=random.uniform(2.20, 3.50)
        ),
        Participant(
            "Dana",
            "consumer",
            budget=1200,
            location="Parklands, Cape Town",
            demand_kwh=10,
            price=random.uniform(2.20, 3.50)
        ),
    ]

    # ensure all participants have a price/bid
    for p in ppl:
        if not p.bids:
            if p.role == "prosumer":
                p.bids = [random.uniform(2.00, 3.20)]
            else:
                p.bids = [random.uniform(2.20, 3.50)]
    return ppl


def main():
    # Fresh logs each run
    try:
        with open('trading_log.txt', 'w') as f:
            f.write(
                f"P2P Energy Trading Simulation - Parklands, Cape Town - "
                f"{datetime.now():%Y-%m-%d %H:%M:%S}\n"
            )

        with open('error_log.txt', 'w') as f:
            f.write(
                f"Error Log - {datetime.now():%Y-%m-%d %H:%M:%S}\n"
            )
    except IOError as e:
        print(f"Warning: Could not write to log files. {e}")

    participants = build_initial_participants()
    coordinator = Coordinator(participants=participants, scale_factor=1)

    root = tk.Tk()

    # global Tk scaling (UI DPI scaling / widget scaling)
    try:
        root.tk.call('tk', 'scaling', 1.35)
    except tk.TclError:
        pass

    gui = EnergyTradingGUI(root, coordinator)
    coordinator.on_update = gui.update_display

    root.mainloop()


if __name__ == "__main__":
    main()
