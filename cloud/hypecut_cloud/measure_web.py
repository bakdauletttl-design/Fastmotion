"""Страница замеров: http://localhost:8080/measure

Таблица всех записей, итог и цена часа, кнопки «Хороший / Плохой» у каждого момента, скачать таблицу для Excel.
В тестовом режиме (DEV_LOGIN=1) открыта без входа. На настоящем сервере нужен ?token=ADMIN_TOKEN.
"""
from __future__ import annotations

import tempfile
from dataclasses import fields
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from . import measure
from .measure_report import Prices, summarize, write_csv


class MarkIn(BaseModel):
    clip: str
    good: bool | None = None


def mount(app: FastAPI, cfg) -> None:
    def allowed(token: str | None) -> None:
        if measure.METER is None:
            raise HTTPException(404, "Замеры выключены (HYPECUT_MEASURE=1)")
        if cfg.dev_login:
            return
        if not cfg.admin_token or token != cfg.admin_token:
            raise HTTPException(401)

    def prices(request: Request) -> Prices:
        kw = {}
        for f in fields(Prices):
            v = request.query_params.get(f.name)
            if v:
                try:
                    kw[f.name] = type(f.default)(float(v.replace(",", ".")))
                except ValueError:
                    pass
        return Prices(**kw)

    @app.get("/measure", include_in_schema=False)
    def measure_page(token: str | None = Query(None), x_admin_token: str | None = Header(None)):
        allowed(token or x_admin_token)
        return HTMLResponse(PAGE, headers={"Cache-Control": "no-store"})

    @app.get("/measure/data", include_in_schema=False)
    def measure_data(request: Request, token: str | None = Query(None), x_admin_token: str | None = Header(None)):
        allowed(token or x_admin_token)
        reports = measure.METER.reports()
        return {"reports": reports, "summary": summarize(reports, prices(request))}

    @app.post("/measure/mark", include_in_schema=False)
    def measure_mark(body: MarkIn, token: str | None = Query(None), x_admin_token: str | None = Header(None)):
        allowed(token or x_admin_token)
        if not measure.METER.mark(body.clip, body.good):
            raise HTTPException(404, "Момент не найден в отчётах")
        return {"ok": True}

    @app.get("/measure/svodka.csv", include_in_schema=False)
    def measure_csv(request: Request, token: str | None = Query(None), x_admin_token: str | None = Header(None)):
        allowed(token or x_admin_token)
        reports = measure.METER.reports()
        out = Path(tempfile.gettempdir()) / "hypecut-svodka-zamerov.csv"
        write_csv(out, reports, summarize(reports, prices(request)))
        return FileResponse(out, media_type="text/csv", filename="svodka-zamerov.csv")


PAGE = r"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Замеры HypeCut</title>
<style>
:root{--bg:#0E0F11;--card:#16171A;--line:#24262B;--fg:#E6E6E8;--dim:#7C7F86;--good:#8FD19E;--bad:#E38B8B}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,Segoe UI,Roboto,sans-serif}
main{max-width:980px;margin:0 auto;padding:20px 16px 60px}h1{font-weight:500;font-size:22px;margin:0 0 4px}
.dim{color:var(--dim)}.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:14px 0}
.big{font-size:30px;font-weight:500}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(135px,1fr));gap:10px 18px}
.grid div b{display:block;font-weight:500;font-size:17px}.grid div span{color:var(--dim);font-size:13px}
details{border-top:1px solid var(--line);padding:10px 0}details:first-of-type{border-top:0}summary{cursor:pointer;list-style:none}
summary::-webkit-details-marker{display:none}.row{display:flex;flex-wrap:wrap;gap:4px 14px;align-items:baseline}
.m{display:flex;gap:10px;align-items:center;padding:7px 0;border-top:1px dashed var(--line)}.m .t{flex:1;min-width:0}.m .btns{display:flex;gap:6px;flex-shrink:0}
button{background:transparent;color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:6px 12px;font:inherit;cursor:pointer}
button.on.g{border-color:var(--good);color:var(--good)}button.on.b{border-color:var(--bad);color:var(--bad)}
input{width:90px;background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:5px 8px;font:inherit}
label{display:flex;flex-direction:column;gap:3px;font-size:13px;color:var(--dim)}.prices{display:flex;flex-wrap:wrap;gap:10px 14px}
a{color:var(--fg)}
</style></head><body><main>
<h1>Замеры обработки</h1>
<div class="dim">Каждая запись (эфир или видео) пишет отчёт в папку data\reports. Отметь моменты: хороший или плохой клип.</div>
<div class="card"><div class="dim">Себестоимость часа (примерно)</div><div class="big" id="cost">…</div>
<div class="dim" id="costParts"></div><div class="grid" id="sum" style="margin-top:12px"></div></div>
<div class="card"><div class="dim" style="margin-bottom:8px">Цены для расчёта (можно поменять)</div><div class="prices" id="prices"></div>
<div style="margin-top:10px"><a id="csv" href="#">Скачать таблицу для Excel</a></div></div>
<div class="card" id="list"><span class="dim">Загрузка…</span></div>
</main><script>
const LABELS={server_usd_month:"Сервер, $/мес",server_cores:"Ядер у сервера",target_load:"Загрузка 0–1",cpu_factor:"Сервер медленнее ПК, раз",ai_in:"ИИ $/1М вход",ai_out:"ИИ $/1М выход",usd_kzt:"₸ за $"};
const tok=new URLSearchParams(location.search).get("token");let P=null;
function q(){const u=new URLSearchParams();if(tok)u.set("token",tok);if(P)for(const k in P)u.set(k,P[k]);return u.toString()}
const n=(v,u="")=>v===null||v===undefined?"—":v+u;
async function load(){const r=await fetch("/measure/data?"+q());const d=await r.json();render(d)}
function render(d){const s=d.summary;if(!P){P=s.prices;drawPrices()}
document.getElementById("csv").href="/measure/svodka.csv?"+q();
document.getElementById("cost").textContent=s.total_usd_per_hour==null?"нет данных":"$"+s.total_usd_per_hour+" ≈ "+s.total_kzt_per_hour+" ₸";
document.getElementById("costParts").textContent=s.total_usd_per_hour==null?"Нужна хотя бы одна запись":"сервер $"+s.server_usd_per_hour+" + нейросеть $"+s.ai_usd_per_hour+" за час записи";
const items=[["Записей",s.records],["Часов записи",s.media_hours],["Обработка на час",n(s.processing_min_per_hour," мин")],["Моментов",s.moments_found],["Хороших",s.good+" из "+(s.good+s.bad)],["Доля хороших",s.good_share==null?"—":Math.round(s.good_share*100)+"%"],["Процессор средн.",n(s.cpu_avg_pct,"%")],["Процессор пик",n(s.cpu_peak_pct,"%")],["Память пик",n(s.ram_peak_mb," МБ")],["Ядер на поток",n(s.cores_per_stream)],["Потоков на сервер",n(s.streams_per_server)],["Токенов в час",n(s.tokens_per_hour)],["$ за хороший клип",n(s.usd_per_good_clip)]];
document.getElementById("sum").innerHTML=items.map(([a,b])=>`<div><b>${b}</b><span>${a}</span></div>`).join("");
const L=document.getElementById("list");if(!d.reports.length){L.innerHTML='<span class="dim">Отчётов пока нет. Добавь канал в эфире или загрузи видео: отчёт появится сам.</span>';return}
const open=new Set([...L.querySelectorAll("details[open]")].map(e=>e.dataset.id));
L.innerHTML=d.reports.map(r=>`<details data-id="${esc(r.id)}" ${open.has(r.id)?"open":""}><summary><div class="row"><b>${esc(r.source)}</b><span class="dim">${r.kind} · ${r.started.replace("T"," ")} · ${r.status}</span></div>
<div class="row dim"><span>запись ${r.media_minutes} мин</span><span>обработка ${r.processing_minutes} мин</span><span>моментов ${r.moments_found}</span><span>хороших ${r.good}/${r.good+r.bad}</span><span>процессор ${n(r.cpu_avg_pct,"%")} (пик ${n(r.cpu_peak_pct,"%")})</span><span>память ${n(r.ram_avg_mb," МБ")} (пик ${n(r.ram_peak_mb," МБ")})</span><span>ИИ ${r.ai_used?"да, "+(r.tokens_in+r.tokens_out)+" ток.":"нет"}</span></div></summary>
${r.moments.map(m=>`<div class="m"><div class="t">${esc(m.title||m.reason||m.clip)}<div class="dim" style="font-size:13px">${m.at_minute!=null?m.at_minute+" мин · ":""}${esc(m.kind)}${m.score!=null?" · оценка "+m.score:""}</div></div>
<div class="btns"><button class="g ${m.good===true?"on":""}" onclick="mark('${esc(m.clip)}',${m.good===true?"null":"true"})">Хороший</button><button class="b ${m.good===false?"on":""}" onclick="mark('${esc(m.clip)}',${m.good===false?"null":"false"})">Плохой</button></div></div>`).join("")||'<div class="dim">Моментов нет</div>'}</details>`).join("")}
function esc(s){return String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
async function mark(clip,good){await fetch("/measure/mark"+(tok?"?token="+encodeURIComponent(tok):""),{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({clip,good})});load()}
function drawPrices(){document.getElementById("prices").innerHTML=Object.keys(LABELS).map(k=>`<label>${LABELS[k]}<input data-k="${k}" value="${P[k]}"></label>`).join("");
document.querySelectorAll("#prices input").forEach(i=>i.onchange=()=>{P[i.dataset.k]=i.value.replace(",",".");load()})}
load();setInterval(load,30000);
</script></body></html>"""
