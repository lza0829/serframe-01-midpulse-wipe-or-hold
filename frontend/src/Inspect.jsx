import React, { useCallback, useEffect, useState } from "react";

async function apiJson(path, opts) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.summary || data.detail || res.statusText);
  return data;
}

function DataTable({ table }) {
  if (!table?.headers) return null;
  return (
    <table>
      <thead>
        <tr>
          {table.headers.map((h) => (
            <th key={h}>{h}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {(table.rows || []).map((row, i) => (
          <tr key={i}>
            {row.map((cell, j) => (
              <td key={j}>{cell}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function CheckList({ checks }) {
  if (!Array.isArray(checks) || !checks.length) return null;
  return (
    <div className="check-scroll">
      <ul className="checklist">
        {checks.map((c, i) => (
          <li key={i} className={c.ok ? "check-ok" : "check-bad"}>
            <span className="check-mark" aria-hidden="true">
              {c.ok ? "✓" : "✗"}
            </span>
            <span className="check-name">{c.name}</span>
            {c.detail && <span className="check-detail">{c.detail}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function Inspect() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [policyBusy, setPolicyBusy] = useState(null);
  const [accept, setAccept] = useState(null);
  const [acceptBusy, setAcceptBusy] = useState(false);

  const load = useCallback(async () => {
    setBusy(true);
    setErr("");
    try {
      setData(await apiJson("/api/inspect"));
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function switchPolicy(token) {
    setPolicyBusy(token);
    setErr("");
    try {
      await apiJson("/api/policy", { method: "POST", body: JSON.stringify({ policy: token }) });
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setPolicyBusy(null);
    }
  }

  async function rerunActive() {
    setBusy(true);
    setErr("");
    try {
      setData(await apiJson("/api/inspect", { method: "POST", body: "{}" }));
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setBusy(false);
    }
  }

  async function runAcceptance() {
    setAcceptBusy(true);
    setErr("");
    setAccept(null);
    try {
      setAccept(await apiJson("/api/acceptance", { method: "POST", body: "{}" }));
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setAcceptBusy(false);
    }
  }

  const options = data?.options?.length
    ? data.options
    : [
        { token: "wipe", label: "mid_wipe 净空重开", short: "净空重开", desc: "脉冲后清空半帧、退回空闲重等起位" },
        { token: "hold", label: "mid_hold 留位续采", short: "留位续采", desc: "位相位紧接脉冲前继续，不抹旧半帧" },
      ];

  return (
    <section className="panel inspect-page">
      <div className="panel-tools">
        <button type="button" disabled={busy} onClick={rerunActive}>
          {busy ? "复现中…" : "复现四路夹具（当前口径）"}
        </button>
        <button type="button" className="btn-copper" disabled={acceptBusy} onClick={runAcceptance}>
          {acceptBusy ? "全量验收中（重跑四门+双口径，约 1–3 分钟）…" : "跑全量验收（双门 + 双口径对调）"}
        </button>
        <button type="button" disabled={busy} onClick={load}>
          刷新巡检读数
        </button>
      </div>

      {err && <p className="err">{err}</p>}
      {data?.ok === true && <span className="chip ok">巡检一致 · 全部检查通过</span>}
      {data?.ok === false && <span className="chip bad">巡检存在冲突或缺账</span>}
      {busy && !data && <span className="chip">读取中…</span>}

      <h2>巡检页面 · 中途清线口径与四路样本</h2>
      <p className="summary">{data?.summary || (busy ? "正在读取双口径账目…" : "暂无数据")}</p>

      <div className="policy-switch" role="group" aria-label="清线口径切换">
        {options.map((opt) => {
          const active = data?.policy === opt.token;
          return (
            <button
              key={opt.token}
              type="button"
              className={`policy-btn ${active ? "active" : ""}`}
              aria-pressed={active}
              disabled={policyBusy !== null}
              onClick={() => switchPolicy(opt.token)}
            >
              <span className="policy-short">
                {policyBusy === opt.token ? "切换中…" : opt.short}
                {active && <span className="policy-current">当前生效</span>}
              </span>
              <span className="policy-label">{opt.label}</span>
              <span className="policy-desc">{opt.desc}</span>
            </button>
          );
        })}
      </div>
      <p className="hint">
        切换写入 data/runs/clear_policy 持久化；冷启动重跑与通关并卷都经同一裁决入口，不会中途换面。
      </p>

      {Array.isArray(data?.gates) && (
        <div className="gate-grid">
          {data.gates.map((g) => (
            <div key={g.key} className={`gate-card ${g.ok ? "gate-ok" : "gate-bad"}`}>
              <span className="gate-mark">{g.ok ? "✓" : "✗"}</span>
              <div>
                <div className="gate-title">{g.title}</div>
                <div className="gate-detail">{g.detail}</div>
              </div>
            </div>
          ))}
          {data?.dual && (
            <div className={`gate-card ${data.dual.ok ? "gate-ok" : "gate-bad"}`}>
              <span className="gate-mark">{data.dual.ok ? "✓" : "✗"}</span>
              <div>
                <div className="gate-title">邻线禁串 · 双线程私有读取</div>
                <div className="gate-detail">
                  甲 [{data.dual.a.join(" ")}] {data.dual.edge_count_a} 沿 /
                  乙 [{data.dual.b.join(" ")}] {data.dual.edge_count_b} 沿；{data.dual.note}
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {data?.lines?.length > 0 && (
        <ol className="facts">
          {data.lines.map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ol>
      )}

      <div className="table-block">
        <h3 className="table-title">双口径账目矩阵（同一批四路样本，换面 M/E 整套对调）</h3>
        <DataTable table={data?.table} />
      </div>

      {Array.isArray(data?.tables) &&
        data.tables.map((t, i) => (
          <div className="table-block" key={i}>
            <h3 className="table-title">{t.title}</h3>
            <DataTable table={t} />
          </div>
        ))}

      <details className="checks-details" open={data?.ok === false}>
        <summary>逐项裁决明细（{data?.checks?.length || 0} 项，来自真实仿真 SFACCT 账目）</summary>
        <CheckList checks={data?.checks} />
      </details>

      {accept && (
        <div className="accept-result">
          <h3 className="table-title">全量验收结果</h3>
          {accept.ok ? <span className="chip ok">ACCEPT_ALL_GREEN</span> : <span className="chip bad">ACCEPT_HAS_FAILURES</span>}
          <p className="summary">{accept.summary}</p>
          {accept.lines?.length > 0 && (
            <pre className="memo">{accept.lines.join("\n")}</pre>
          )}
          <DataTable table={accept.table} />
          {accept.report_path && <p className="hint">机器账目：{accept.report_path}</p>}
        </div>
      )}
    </section>
  );
}
