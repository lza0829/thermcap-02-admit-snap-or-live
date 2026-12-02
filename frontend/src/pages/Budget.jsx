import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Budget() {
  const [data, setData] = useState(null);
  const [evi, setEvi] = useState(null);
  const [points, setPoints] = useState(41);
  const [bypass, setBypass] = useState(null);
  const [err, setErr] = useState("");
  const load = () => api("/预算").then(setData).catch((e) => setErr(String(e.message || e)));
  // 只读旁证：看不触发扣点
  const loadEvi = () => api("/预算/旁证").then(setEvi).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); loadEvi(); }, []);
  const reset = async () => {
    setErr("");
    try {
      await api("/预算/重置", { method: "POST", body: "{}" });
      await load(); await loadEvi();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };
  const deduct = async () => {
    setErr("");
    try {
      const r = await api("/预算/旁路扣点", { method: "POST", body: JSON.stringify({ points: Number(points) }) });
      setBypass(r);
      await load(); await loadEvi();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };
  const left = data?.余量 ?? 0;
  const cap = data?.上限 ?? 1;
  const pct = Math.max(0, Math.min(100, (left / cap) * 100));
  return (
    <div>
      <h1>预算</h1>
      <p className="lead">热预算点数。旁路扣点可把余量扣穿；已起的许写只听按下前快照，不被穿零否决。</p>
      {err && <div className="err">{err}</div>}
      <div className="card">
        <h2>余量 / 上限</h2>
        <div className="metric" data-testid="budget-left">{left} / {cap}</div>
        <div className="bar" style={{ marginTop: 10 }}><i style={{ width: `${pct}%` }} /></div>
      </div>
      <div className="row">
        <button className="primary" onClick={reset}>重置预算</button>
        <button onClick={() => { load(); loadEvi(); }}>刷新</button>
      </div>
      <div className="card" style={{ marginTop: 12 }}>
        <h2>旁路扣点</h2>
        <div className="row">
          <input type="number" value={points} onChange={(e) => setPoints(e.target.value)} />
          <button data-testid="bypass-submit" onClick={deduct}>旁路扣点</button>
        </div>
        {bypass && <div className="muted" data-testid="bypass-receipt">回执 {bypass.回执} · 余量 {bypass.余量}</div>}
        {evi?.最近旁路 && <div className="muted">只读旁证：{evi.最近旁路.detail}（{evi.最近旁路.at}）</div>}
      </div>
    </div>
  );
}
