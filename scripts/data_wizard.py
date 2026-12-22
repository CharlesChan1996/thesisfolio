"""QuantStudio 数据导入向导（Tkinter）
选择市场 / 品种 / 周期 / 日期范围 → 用 AKShare 下载 → 统一写入 data/bars/*.parquet
"""
from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from quantstudio import datalake  # noqa: E402
from quantstudio import datacatalog as cat  # noqa: E402
import scripts.data_import as di  # noqa: E402

MARKETS = [("futures", "期货（主力连续）"), ("stock", "A股股票"), ("index", "指数"), ("etf", "ETF"), ("file", "本地 CSV/Excel")]
INTERVALS = [("d", "日线"), ("1m", "1分钟（近期）"), ("5m", "5分钟（近期）"), ("15m", "15分钟（近期）"),
             ("30m", "30分钟（近期）"), ("60m", "60分钟（近期）")]


class Wizard:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("QuantStudio 数据导入向导")
        root.geometry("820x640")
        self.q: queue.Queue = queue.Queue()
        self.running = False
        self.market = tk.StringVar(value="futures")
        self.interval = tk.StringVar(value="d")
        self.adjust = tk.StringVar(value="qfq")
        self.start = tk.StringVar(value=(datetime.now() - timedelta(days=365 * 3)).strftime("%Y-%m-%d"))
        self.end = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d"))
        self.file_path = tk.StringVar(value="")
        self.file_symbol = tk.StringVar(value="")
        self.file_exchange = tk.StringVar(value="CUSTOM")
        self._build()
        self._on_market_change()
        self._refresh_status()
        self.root.after(100, self._poll)

    # ---------- UI ----------
    def _build(self):
        pad = dict(padx=8, pady=4)
        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)

        ttk.Label(top, text="市场").grid(row=0, column=0, sticky="w")
        self.cb_market = ttk.Combobox(top, state="readonly", width=18,
                                      values=[f"{label}" for _, label in MARKETS])
        self.cb_market.current(0)
        self.cb_market.grid(row=0, column=1, sticky="w", padx=(4, 16))
        self.cb_market.bind("<<ComboboxSelected>>", lambda e: self._on_market_change())

        ttk.Label(top, text="周期").grid(row=0, column=2, sticky="w")
        self.cb_interval = ttk.Combobox(top, state="readonly", width=16,
                                        values=[label for _, label in INTERVALS])
        self.cb_interval.current(0)
        self.cb_interval.grid(row=0, column=3, sticky="w", padx=(4, 16))

        ttk.Label(top, text="复权").grid(row=0, column=4, sticky="w")
        self.cb_adjust = ttk.Combobox(top, state="readonly", width=10, values=["前复权", "后复权", "不复权"])
        self.cb_adjust.current(0)
        self.cb_adjust.grid(row=0, column=5, sticky="w", padx=(4, 0))

        top2 = ttk.Frame(self.root)
        top2.pack(fill="x", **pad)
        ttk.Label(top2, text="开始日期").grid(row=0, column=0, sticky="w")
        ttk.Entry(top2, textvariable=self.start, width=12).grid(row=0, column=1, padx=(4, 16))
        ttk.Label(top2, text="结束日期").grid(row=0, column=2, sticky="w")
        ttk.Entry(top2, textvariable=self.end, width=12).grid(row=0, column=3, padx=(4, 16))
        ttk.Label(top2, text="（分钟线为免费源近期数据，起止日期可能不生效）", foreground="#666").grid(row=0, column=4, sticky="w")

        self.body = ttk.Frame(self.root)
        self.body.pack(fill="both", expand=False, **pad)

        btns = ttk.Frame(self.root)
        btns.pack(fill="x", **pad)
        self.btn_start = ttk.Button(btns, text="▶ 开始下载", command=self._start_download)
        self.btn_start.pack(side="left")
        ttk.Button(btns, text="↻ 更新已下载数据", command=self._start_update).pack(side="left", padx=6)
        ttk.Button(btns, text="⟳ 刷新数据湖状态", command=self._refresh_status).pack(side="left", padx=6)
        ttk.Button(btns, text="打开数据目录", command=self._open_dir).pack(side="left", padx=6)

        self.status = ttk.Label(self.root, text="", foreground="#245")
        self.status.pack(fill="x", padx=8)

        logf = ttk.Frame(self.root)
        logf.pack(fill="both", expand=True, **pad)
        self.log = tk.Text(logf, height=16, wrap="word", font=("Consolas", 9))
        sb = ttk.Scrollbar(logf, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        self.log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

    def _clear_body(self):
        for w in self.body.winfo_children():
            w.destroy()

    def _on_market_change(self):
        label = self.cb_market.get()
        self.market.set(next(k for k, v in MARKETS if v == label))
        self._clear_body()
        m = self.market.get()
        if m == "futures":
            ttk.Label(self.body, text="期货主力连续（可多选，按住 Ctrl/Shift）：").pack(anchor="w")
            sf = ttk.Frame(self.body); sf.pack(fill="x")
            ttk.Label(sf, text="搜索：").pack(side="left")
            self.fut_search = tk.StringVar()
            e = ttk.Entry(sf, textvariable=self.fut_search, width=20); e.pack(side="left", padx=4)
            e.bind("<KeyRelease>", lambda ev: self._fill_futures())
            self.lb = tk.Listbox(self.body, selectmode="extended", height=10)
            self.lb.pack(fill="both", expand=True, pady=4)
            self._futures = cat.futures_main_list(refresh=False)
            self._fill_futures()
            bf = ttk.Frame(self.body); bf.pack(fill="x")
            ttk.Button(bf, text="全选", command=lambda: self.lb.select_set(0, "end")).pack(side="left")
            ttk.Button(bf, text="清空", command=lambda: self.lb.selection_clear(0, "end")).pack(side="left", padx=4)
            ttk.Button(bf, text="刷新品种列表(AKShare)", command=self._refresh_futures_list).pack(side="left", padx=4)
            ttk.Label(bf, text=" 也可在下方手动补充代码（如 RB2510）：").pack(side="left")
            self.extra = tk.StringVar()
            ttk.Entry(bf, textvariable=self.extra, width=18).pack(side="left")
        elif m in ("stock", "index", "etf"):
            if m == "stock":
                ttk.Label(self.body, text="A股代码（逗号/空格分隔，6 位数字，如 600519,000001,300750）：").pack(anchor="w")
                self.extra = tk.StringVar(value="600519, 000001")
                ttk.Entry(self.body, textvariable=self.extra).pack(fill="x", pady=4)
            elif m == "index":
                ttk.Label(self.body, text="选择指数（可多选，或在下方输入其它 6 位指数代码）：").pack(anchor="w")
                self.extra = tk.StringVar()
                for code, name, ex in cat.INDEX_DEFAULTS:
                    ttk.Checkbutton(self.body, text=f"{code}  {name} ({ex})").pack(anchor="w")
                self.idx_defaults_list = cat.INDEX_DEFAULTS
                ttk.Label(self.body, text="其它代码（逗号分隔）：").pack(anchor="w")
                ttk.Entry(self.body, textvariable=self.extra).pack(fill="x", pady=4)
            else:
                ttk.Label(self.body, text="选择 ETF（可多选，或在下方输入其它 6 位代码）：").pack(anchor="w")
                self.extra = tk.StringVar()
                for code, name, ex in cat.ETF_DEFAULTS:
                    ttk.Checkbutton(self.body, text=f"{code}  {name} ({ex})").pack(anchor="w")
                ttk.Label(self.body, text="其它代码（逗号分隔）：").pack(anchor="w")
                ttk.Entry(self.body, textvariable=self.extra).pack(fill="x", pady=4)
        else:  # file
            ttk.Label(self.body, text="导入本地 CSV/Excel：需含列 date/datetime、open、high、low、close（可选 volume、amount、open_interest）。").pack(anchor="w")
            f1 = ttk.Frame(self.body); f1.pack(fill="x", pady=4)
            ttk.Label(f1, text="文件：").pack(side="left")
            ttk.Entry(f1, textvariable=self.file_path, width=55).pack(side="left", padx=4)
            ttk.Button(f1, text="选择…", command=self._pick_file).pack(side="left")
            f2 = ttk.Frame(self.body); f2.pack(fill="x", pady=4)
            ttk.Label(f2, text="代码：").pack(side="left")
            ttk.Entry(f2, textvariable=self.file_symbol, width=12).pack(side="left", padx=4)
            ttk.Label(f2, text="交易所：").pack(side="left")
            ttk.Entry(f2, textvariable=self.file_exchange, width=10).pack(side="left", padx=4)
        self._on_interval_change()

    def _on_interval_change(self):
        pass

    def _pick_file(self):
        p = filedialog.askopenfilename(filetypes=[("CSV/Excel", "*.csv *.xlsx *.xls"), ("All", "*.*")])
        if p:
            self.file_path.set(p)

    def _open_dir(self):
        import os
        d = ROOT / "data"
        d.mkdir(parents=True, exist_ok=True)
        os.startfile(str(d))

    def _fill_futures(self):
        kw = self.fut_search.get().strip().lower()
        self.lb.delete(0, "end")
        for it in self._futures:
            text = f"{it['symbol']:<6} {it['exchange']:<7} {it['name']}"
            if kw and kw not in text.lower():
                continue
            self.lb.insert("end", text)

    def _refresh_futures_list(self):
        self._log("正在从 AKShare 获取主力连续列表…")
        def work():
            try:
                self._futures_live = cat.futures_main_list(refresh=True)
                self.q.put(("futures_list", self._futures_live))
            except Exception as e:
                self.q.put(("log", f"刷新失败：{e}"))
        threading.Thread(target=work, daemon=True).start()

    # ---------- 日志/状态 ----------
    def _log(self, msg: str):
        self.log.insert("end", msg + "\n")
        self.log.see("end")

    def _poll(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self._log(payload)
                elif kind == "done":
                    self.running = False
                    self.btn_start.configure(state="normal")
                    self._refresh_status()
                    self._log("---- 任务结束 ----")
                elif kind == "futures_list":
                    self._futures = payload
                    self._fill_futures()
        except queue.Empty:
            pass
        self.root.after(120, self._poll)

    def _refresh_status(self):
        rows = datalake.summary()
        total = sum(r["count"] for r in rows)
        self.status.configure(text=f"数据湖：{len(rows)} 个数据集，共 {total:,} 行 → {ROOT / 'data' / 'bars'}")

    # ---------- 操作 ----------
    def _selected_symbols(self) -> list[str]:
        m = self.market.get()
        if m == "futures":
            syms = []
            for i in self.lb.curselection():
                syms.append(self.lb.get(i).split()[0])
            extra = self.extra.get().replace("，", ",").replace(" ", ",")
            syms += [s for s in extra.split(",") if s.strip()]
            return list(dict.fromkeys(s.strip() for s in syms if s.strip()))
        if m in ("index", "etf"):
            syms = []
            defaults = self.idx_defaults_list if m == "index" else cat.ETF_DEFAULTS
            for w in self.body.winfo_children():
                if isinstance(w, ttk.Checkbutton) and (w.instate(["selected"]) or w.instate(["alternate"])):
                    syms.append(w.cget("text").split()[0])
            extra = self.extra.get().replace("，", ",").replace(" ", ",")
            syms += [s for s in extra.split(",") if s.strip()]
            return list(dict.fromkeys(s.strip() for s in syms if s.strip()))
        if m == "stock":
            extra = self.extra.get().replace("，", ",").replace(" ", ",")
            return [s.strip() for s in extra.split(",") if s.strip()]
        return []

    def _interval_value(self):
        label = self.cb_interval.get()
        return next(k for k, v in INTERVALS if v == label)

    def _adjust_value(self):
        label = self.cb_adjust.get()
        return {"前复权": "qfq", "后复权": "hfq", "不复权": ""}.get(label, "qfq")

    def _busy(self, fn):
        if self.running:
            messagebox.showinfo("提示", "任务正在运行，请稍候…")
            return
        self.running = True
        self.btn_start.configure(state="disabled")
        threading.Thread(target=fn, daemon=True).start()

    def _start_download(self):
        m = self.market.get()
        if m == "file":
            path, sym = self.file_path.get().strip(), self.file_symbol.get().strip()
            if not path or not sym:
                messagebox.showwarning("提示", "请选择文件并填写代码")
                return
            def work():
                try:
                    di.import_file(path, sym, self.file_exchange.get().strip() or "CUSTOM",
                                   self._interval_value(), log=lambda s: self.q.put(("log", s)))
                except Exception as e:
                    self.q.put(("log", f"[失败] {type(e).__name__}: {e}"))
                self.q.put(("done", None))
            self._busy(work)
            return
        syms = self._selected_symbols()
        if not syms:
            messagebox.showwarning("提示", "请至少选择一个品种/代码")
            return
        interval, adjust = self._interval_value(), self._adjust_value()
        start, end = self.start.get().strip() or None, self.end.get().strip() or None
        def work():
            di.do_import(m, syms, interval, start, end, adjust if m in ("stock", "etf") else "",
                         log=lambda s: self.q.put(("log", s)))
            self.q.put(("done", None))
        self._busy(work)

    def _start_update(self):
        def work():
            di.do_update(log=lambda s: self.q.put(("log", s)))
            self.q.put(("done", None))
        self._busy(work)


def main():
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", 1.25)
    except Exception:
        pass
    Wizard(root)
    root.mainloop()


if __name__ == "__main__":
    main()
