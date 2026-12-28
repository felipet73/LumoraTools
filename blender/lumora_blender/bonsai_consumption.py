"""Compare warehouse use with budget and scheduled quantities.

The ledger belongs to a schedule. A confirmed FIFO use is credited once at
each applicable level. Ambiguous assignments are never inferred from progress.
"""
import json
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from .bonsai_tracking import digest, dump, lookup

ZERO = Decimal(0)


def decimal(value):
    try:
        v = Decimal(str(value))
        if v.is_finite() and abs(v) <= 10**15:
            return v
    except InvalidOperation:
        pass
    raise ValueError("Valor inválido en el consumo de Bodega")


def string(v):
    return format(v.quantize(Decimal(".00000001")).normalize(), 'f') if v is not None else None


def canonical(unit):
    return unit.strip().lower().replace("²", "2").replace("³", "3")


def split(total, weights):
    # Keep the sum exact, including the last cent or fractional unit.
    weights = {k:v for k,v in weights.items() if v>0}
    remaining = total
    divisor = sum(weights.values())
    result = {}
    for i,(key,value) in enumerate(weights.items()):
        piece = remaining if i+1==len(weights) else total*value/divisor
        result[key] = piece
        remaining -= piece
    return result


def add(row, field, amount):
    if amount is not None:
        row[field] = (row[field] or ZERO) + amount


def properties(view, target, key, name, values):
    props = []
    for label,val in values.items():
        if val is None or val=="":
            continue
        if isinstance(val, Decimal):
            value = view.f.createIfcReal(float(val))
        else:
            value = view.f.createIfcText(val if isinstance(val,str) else dump(val))
        props.append(view.f.createIfcPropertySingleValue(label, None, value, None))
    pset = view.root("IfcPropertySet", key, Name=name, HasProperties=props)
    view.root("IfcRelDefinesByProperties", key, RelatedObjects=[target], RelatingPropertyDefinition=pset)


def build(view, data):
    warehouse=data["warehouse"]
    plan=data["schedule"]
    if not plan or not warehouse["project"] or not warehouse["model"]:
        raise ValueError("Selecciona el cronograma del proyecto y el IFC correspondiente")
    through=warehouse.get("through") or ""
    if through:
        date.fromisoformat(through)
    view.doc=["warehouse",plan["id"]]
    view.current={}
    marker=view.guid("IfcGroup","uses")
    original=lookup(view.active,marker)
    previous=json.loads(original.Description) if original and original.is_a("IfcGroup") else {}
    if previous and previous["project"]!=warehouse["project"]:
        raise ValueError("Cambió el proyecto de Bodega. Revisa el vínculo del IFC")
    # A document present without this section (e.g. insufficient access) does
    # not own this index and cannot silently replace an earlier reading with 0.
    inventory=view.root("IfcGroup","uses",Name="Bodega · "+plan["name"],ObjectType="Lumora_Bodega")
    tasks={x["id"]:x for x in plan["rows"]}
    task_links=defaultdict(dict)
    budgets={(b["id"],l["id"]):l for b in data["budgets"] for l in b["rows"] if l["kind"]=="ITEM"}
    resources={r["id"]:r for doc in [*data["budgets"],plan] for r in doc["resources"]}
    sources={(s["budgetId"],s["lineId"]):s for s in warehouse["lines"]}
    if len(sources)!=len(warehouse["lines"]) or sources.keys()!=budgets.keys():
        raise ValueError("La lectura de Bodega no cubre todos los rubros")
    planned=defaultdict(dict)
    for task in tasks.values():
        tid=task["id"]
        shares=defaultdict(list)
        for link in task["shares"]:
            k=(link["budgetId"],link["lineId"])
            shares[k].append(link)
            task_links[k][tid]=shares[k]
        for use in task["uses"]:
            rid=use["id"]
            weights={}
            for k,parts in shares.items():
                if any(u["id"]==rid for u in budgets[k]["uses"]):
                    q=decimal(budgets[k]["quantity"])
                    proportion=sum(decimal(p["quantity"]) for p in parts)
                    weights[k]=proportion/q if q else ZERO
                    weights[k]*=sum(decimal(u["quantity"]) for u in budgets[k]["uses"] if u["id"]==rid)
            if len(weights)==1 or (not weights and len(shares)==1):
                weights={next(iter(weights or shares)):Decimal(1)}
            for k,part in split(decimal(use["quantity"]),weights).items():
                planned[k,tid][rid]=(part,len(weights)>1)

    rates={key: decimal(r["price"]) for key,r in resources.items() if r.get("price") is not None}
    rows,choices,history,seen={},[],{},set()
    notes=set()
    decisions=warehouse.get("allocations",{})
    pending=0
    count=0
    names={b["id"]:b["name"] for b in data["budgets"]}
    for key,line in budgets.items():
        source=sources[key]
        budget,lid=key
        items={u["id"]:decimal(u["quantity"]) for u in line["uses"]}
        qty=decimal(line["quantity"])
        links=task_links[key]
        refs=source["measurements"]
        products={}
        for raw in line["products"]:
            p=view.product(raw)
            if p:
                products[raw]=p.GlobalId
        all_products=set(products.values())
        complete=bool(source["complete"]) and bool(products) and len(products)==len(line["products"])
        if not complete and line["products"]:
            notes.add("Hay elementos sin identificar. Revisa las asignaciones del rubro "+line["code"])
        def weights(ids):
            values=defaultdict(Decimal)
            for m in refs:
                if ids and not ids.intersection(m["path"]):
                    continue
                if m["product"] not in products or m.get("quantity") is None:
                    return {}
                values[products[m["product"]]]+=decimal(m["quantity"])
            return values if all(v>=0 for v in values.values()) else {}

        targets={}
        parts={}
        for tid,shares in links.items():
            ids=set(i for part in shares for i in part["measurementIds"])
            selection=[m for m in refs if ids.intersection(m["path"])] if ids else refs
            subset={products[m["product"]] for m in selection if m["product"] in products} if ids else set(all_products)
            explicit=tasks[tid].get("directProducts",[])
            if explicit and not ids:
                chosen={products[r] for r in explicit if r in products}
                if chosen:
                    subset=chosen
            targets[tid]=subset
            parts[tid]=sum(decimal(p["quantity"]) for p in shares)

        def comparison(rid,level,ref=""):
            ident=(*key,rid,level,ref)
            if ident not in rows:
                r=resources[rid]
                rows[ident]=dict(budget=budget,line=lid,resource=rid,level=level,target=ref,
                                 code=r["code"],name=r["name"],unit=r["unit"],item=line["name"],
                                 task=tasks[ref]["name"] if level=="activity" else None,
                                 product=view.external[ref].Name if level=="element" else None,
                                 budgeted=None,planned=None,actual=None,cost=None,derived=False,uses=[])
            return rows[ident]

        for gid in all_products:
            # Keep the set of valid destinations even when product takeoff
            # quantities are unavailable. No equal division by object count.
            for rid in items:
                comparison(rid,"element",gid)
        for rid in items.keys()|{r for tid in links for r in planned[key,tid]}:
            row=comparison(rid,"line")
            row["budgeted"]=items.get(rid)
            if rid in items and complete:
                w=weights(set())
                if len(all_products)==1:
                    w={next(iter(all_products)):Decimal(1)}
                elif abs(sum(w.values())-qty)>Decimal(".005") or set(w)!=all_products:
                    w={}
                for gid,portion in split(items[rid],w).items():
                    child=comparison(rid,"element",gid)
                    child["budgeted"]=portion
                    child["derived"]=len(w)>1
            for tid in links:
                part,prorated=planned[key,tid].get(rid,(None,False))
                if rid not in items and part is None:
                    continue
                activity=comparison(rid,"activity",tid)
                if qty and rid in items:
                    activity["budgeted"]=items[rid]*parts[tid]/qty
                    activity["derived"]=parts[tid]!=qty
                add(row,"planned",part)
                activity["planned"]=part
                activity["derived"]|=prorated
                row["derived"]|=prorated
                if part is None:
                    continue
                ids=set(i for share in links[tid] for i in share["measurementIds"])
                w=weights(ids)
                if len(targets[tid])==1 and complete:
                    w={next(iter(targets[tid])):Decimal(1)}
                elif not complete or set(w)!=targets[tid] or abs(sum(w.values())-parts[tid])>Decimal(".005"):
                    w={}
                for gid,portion in split(part,w).items():
                    child=comparison(rid,"element",gid)
                    add(child,"planned",portion)
                    child["derived"]|=len(w)>1 or prorated

        for m in source["stock"]:
            # Inventory and APU IDs are different namespaces. Only unique
            # code + unit matches qualify for automatic reconciliation.
            candidates=[r for r in resources.values() if r["id"] in items and
                        canonical(r["unit"])==canonical(m["unit"]) and r["kind"]!="MO"]
            matches=[r["id"] for r in candidates if m["code"].strip() and
                     r["code"].strip().casefold()==m["code"].strip().casefold()]
            auto=matches[0] if len(matches)==1 else ""
            destinations=[dict(id=t,label=tasks[t]["code"]+" · "+tasks[t]["name"],products=sorted(targets[t])) for t in links]
            elements=[dict(id=g,label=view.external[g].Name or g) for g in sorted(all_products)]
            for event in m["events"]:
                uid=event["id"]
                if not uid or uid in seen:
                    raise ValueError("Consumo repetido en la lectura de Bodega")
                seen.add(uid)
                date.fromisoformat(event["day"])
                if through and event["day"]>through:
                    continue
                amount=decimal(event["quantity"])
                cost=decimal(event["cost"])
                if amount<=0 or cost<0:
                    raise ValueError("Revisa la cantidad y el costo del uso confirmado")
                count+=1
                sig=digest([key,m["id"],m["unit"],event])
                saved=previous.get("history",{}).get(uid,{})
                override=decisions.get(uid)
                if override is None and saved.get("sig")==sig:
                    override=saved["decision"]
                valid={r["id"] for r in candidates}
                fallback=dump(["stock",m["id"]])
                resources[fallback]=m
                chosen=override.get("resource") if override else auto
                if chosen not in valid:
                    chosen=""
                rid=chosen or fallback
                if not chosen:
                    notes.add("Material sin equivalencia en el APU · "+m["code"]+" "+m["unit"])
                sole=next(iter(links)) if len(links)==1 else ""
                allowed=targets[sole] if sole else all_products
                one=next(iter(allowed)) if complete and len(allowed)==1 else ""
                default=[dict(task=sole,element=one,quantity=string(amount))]
                slices=override["parts"] if override else default
                if not slices or len(slices)>1000 or any(decimal(s["quantity"])<=0 or decimal(s["quantity"])%Decimal(".001") for s in slices) or sum(
                        decimal(s["quantity"]) for s in slices)!=amount:
                    raise ValueError("La distribución debe sumar el uso registrado · "+m["name"])
                split_cost=cost
                missing=False
                normalized=[]
                for i,s in enumerate(slices):
                    tid=s["task"] if s["task"] in links else ""
                    gid=s["element"] if s["element"] in (targets[tid] if tid else all_products) else ""
                    if tid!=s["task"] or gid!=s["element"]:
                        notes.add("Cambió un destino de Bodega. Revisa "+line["name"])
                    q=decimal(s["quantity"])
                    charge=split_cost if i==len(slices)-1 else min(split_cost,(cost*q/amount).quantize(Decimal(".01"),rounding=ROUND_HALF_UP))
                    split_cost-=charge
                    missing|=not tid or not gid or not chosen
                    normalized.append(dict(task=tid,element=gid,quantity=string(q)))
                    audit=dict(event,quantity=string(q),cost=string(charge),task=tid,element=gid,
                               activity=tasks[tid]["name"] if tid else None,
                               material=m["id"],origin="Revisión" if override else "Único" if tid or gid else "Rubro")
                    applicable=[comparison(rid,"line")]
                    if tid:
                        applicable.append(comparison(rid,"activity",tid))
                    if gid:
                        applicable.append(comparison(rid,"element",gid))
                    for item in applicable:
                        add(item,"actual",q)
                        add(item,"cost",charge)
                        item["uses"].append(audit)
                pending+=int(missing)
                decision=dict(resource=chosen,parts=normalized)
                if override:
                    history[uid]=dict(sig=sig,decision=decision)
                choices.append(dict(id=uid,budget=budget,line=lid,label=line["code"]+" · "+line["name"],
                    name=m["name"],code=m["code"],unit=m["unit"],amount=string(amount),day=event["day"],
                    cost=string(cost),invoice=event.get("invoice"),dispatch=event.get("dispatch"),
                    pending=missing,decision=decision,manual=bool(override),
                    resources=[dict(id=r["id"],label=r["code"]+" · "+r["name"]) for r in candidates],
                    tasks=destinations,products=elements))

    if set(decisions)-{x["id"] for x in choices}:
        raise ValueError("Cambió la lectura de Bodega. Vuelve a consultar los consumos")
    # A prior manual split must survive a temporary earlier cut.
    shown={c["id"] for c in choices}
    for uid,record in previous.get("history",{}).items():
        if uid in seen and uid not in shown:
            history[uid]=record
    inventory.Description=dump(dict(project=warehouse["project"],history=history))
    properties(view,view.schedule,"summary","Lumora_Bodega",dict(Proyecto=warehouse["project"],
        FechaCorte=through or "Todos los usos confirmados",Usos=count,PorAsignar=pending))
    output=[]
    for ident,row in sorted(rows.items()):
        budget,lid,rid,level,target=ident
        host={"line":view.items[budget,lid],"element":view.by_gid.get(target),"activity":view.tasks.get(target)}[level]
        values=dict(Rubro=row["item"],PresupuestoId=budget,RubroId=lid,Recurso=row["name"],
            Codigo=row["code"],Unidad=row["unit"],Presupuestado=row["budgeted"],Planificado=row["planned"],
            Ejecutado=row["actual"],CostoEjecutadoUSD=row["cost"],Corte=through or "Total",
            OrigenPlan="Proporcional" if row["derived"] else "Directo",
            Estado="Registrado" if row["uses"] else "Sin uso asignado",Movimientos=row["uses"] or None)
        if rid in rates:
            values["PrecioUnitarioUSD"]=rates[rid]
            for field,k in [("CostoPresupuestadoUSD","budgeted"),("CostoPlanificadoUSD","planned")]:
                if row[k] is not None:
                    values[field]=(row[k]*rates[rid]).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
        if row["actual"] is not None:
            for field,k in [("DesvioPlan","planned"),("DesvioPresupuesto","budgeted")]:
                if row[k] is not None:
                    values[field]=row["actual"]-row[k]
        values["Cronograma"]=plan["name"]
        values["CronogramaId"]=plan["id"]
        values["Presupuesto"]=names[budget]
        if len(row["uses"])==1:
            record=row["uses"][0]
            values.update(FechaUso=record["day"],Factura=record.get("invoice"),Egreso=record.get("dispatch"),
                          Lote=record.get("lot"),Asiento=record.get("entry"),IdUso=record["id"])
        suffix=digest([plan["id"],ident])[:10]
        title="Lumora_Bodega · "+str(row["code"])[:48]+" · "+suffix
        properties(view,host,ident,title,values)
        if level=="line" and rid in view.resources:
            properties(view,view.resources[rid],["resource",*ident],title,values)
        output.append({k:string(v) if isinstance(v,Decimal) else v for k,v in row.items() if k!="uses"})
    view.declare(plan,[inventory])
    return dict(mapId=view.guid("IfcRelDeclares","index"), rows=output,choices=choices,pending=pending,warnings=sorted(notes),count=count)
