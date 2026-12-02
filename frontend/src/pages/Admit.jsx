import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Admit() {
  const [data, setData] = useState(null);
  const [payload, setPayload] = useState("余扣乙");
  const [snap, setSnap] = useState(null); // 按下前抄下的余量与档名快照
  const [last, setLast] = useState(null);
  const [err, setErr] = useState("");
  const load = () => api("/许写").then(setData).catch((e) => setErr(String(e.message || e)));
  // 抄快照：按下前把余量与档名钉死，本笔只准听这一侧
  const copySnap = async () => {
    try {
      const b = await api("/预算");
      const t = await api("/档位");
      setSnap({ left: b.余量, tier: t.档位 });
    } catch (e) {
      setErr(String(e.message || e));
    }
  };
  useEffect(() => { load(); copySnap(); }, []);
  const submit = async () => {
    setErr("");
    if (!snap) { setErr("缺按下前快照，先抄余量与档名"); return; }
    try {
      const r = await api("/许写", {
        method: "POST",
        body: JSON.stringify({ payload, snap_left: snap.left, snap_tier: snap.tier }),
      });
      setLast(r);
      await load();
      await copySnap(); // 为下一笔重抄快照
    } catch (e) {
      setErr(String(e.message || e));
    }
  };
  return (
    <div>
      <h1>许写</h1>
      <p className="lead">按下前抄余量与档名钉死为快照，本笔只听快照；中途旁路扣穿不否决。回执和落点要能对上。</p>
      {err && <div className="err">{err}</div>}
      <div className="card">
        <h2>按下前快照（写前抄）</h2>
        <div className="row" style={{ alignItems: "center" }}>
          <span>写前余量 <b data-testid="snap-left">{snap ? snap.left : "-"}</b></span>
          <span>写前档名 <b data-testid="snap-tier">{snap ? snap.tier : "-"}</b></span>
          <button onClick={copySnap}>重抄快照</button>
        </div>
      </div>
      <div className="row">
        <input value={payload} onChange={(e) => setPayload(e.target.value)} />
        <button className="primary" data-testid="admit-submit" onClick={submit}>申请许写</button>
        <button onClick={() => { load(); copySnap(); }}>刷新</button>
      </div>
      {last && (
        <div className="card">
          <h2>最近回执（同屏对拍）</h2>
          <div className={String(last.结果).startsWith("成功") ? "ok" : "bad"} data-testid="receipt-result">{last.结果}</div>
          <div className="grid" style={{ marginTop: 8 }}>
            <div>写前余量<div className="metric" data-testid="left-before">{last.预算前}</div></div>
            <div>写后余量<div className="metric" data-testid="left-after">{last.预算余}</div></div>
            <div>落点<div className="metric" data-testid="landed-cell">{last.落点}</div></div>
            <div>听法<div className="metric" data-testid="listen-mode">{last.听法}</div></div>
          </div>
          <div className="muted" style={{ marginTop: 8 }}>
            写前档名拓印 {last.档位前} · 写后档名拓印 {last.档位后} · 预算余 {last.预算余}
          </div>
          <div className="muted">旁证 {last.旁证}</div>
        </div>
      )}
      <div className="card" style={{ marginTop: 12 }}>
        <h2>落点</h2>
        <table>
          <thead><tr><th>键</th><th>值</th></tr></thead>
          <tbody>
            {(data?.落点 || []).map((r) => <tr key={r.key}><td>{r.key}</td><td>{r.value}</td></tr>)}
          </tbody>
        </table>
      </div>
      <div className="card" style={{ marginTop: 12 }}>
        <h2>回执列表</h2>
        <table>
          <thead><tr><th>结果</th><th>载荷</th><th>所见档</th><th>预算后</th><th>听法</th><th>时间</th></tr></thead>
          <tbody>
            {(data?.回执 || []).map((r) => (
              <tr key={r.id}><td>{r.result}</td><td>{r.payload}</td><td>{r.tier_seen}</td><td>{r.budget_after}</td><td>{r.listen}</td><td>{r.at}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
