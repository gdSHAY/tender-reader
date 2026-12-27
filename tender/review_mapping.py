"""Template preview and explicit human row correspondences for non-standard BOQs."""
import json
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

from fastapi import File, HTTPException, UploadFile, Form
from openpyxl import load_workbook
from pydantic import BaseModel, Field

from .boq import ALIASES, REQUIRED


def decode_mapping(raw):
    try:
        cfg = json.loads(raw)
        if not isinstance(cfg,dict) or not cfg or len(cfg)>40: raise ValueError()
        for spec in cfg.values():
            if not 1<=int(spec["header"])<=30: raise ValueError()
            columns=spec["columns"]
            if not REQUIRED<=columns.keys() or not set(columns)<=ALIASES.keys():raise ValueError()
            if not all(type(v) is int and 1<=v<=256 for v in columns.values()):raise ValueError()
            if len(set(columns.values()))!=len(columns):raise ValueError()
        return cfg
    except (KeyError,TypeError,ValueError,AttributeError):
        raise HTTPException(400,"列映射需含编码、名称、单位和工程量，且不能重复使用列")


class RowRef(BaseModel):
    sheet: str
    row: int=Field(gt=0)


class Pair(BaseModel):
    version: int
    base: RowRef
    offer: RowRef
    owner: str=Field(min_length=1,max_length=80)


def install_mapping_routes(api,store,get_case,mutate,refresh,active,parsed):
    @api.post("/cases/{id}/preview")
    def preview(id:str,file:UploadFile=File(...)):
        with store.connect() as db:
            get_case(db,id)
        try:
            raw=file.file.read(50*1024*1024+1)
            if len(raw)>50*1024*1024: raise ValueError("单文件上限 50 MB")
            with ZipFile(BytesIO(raw)) as archive:
                if sum(i.file_size for i in archive.infolist())>80*1024*1024:raise ValueError("工作簿太大")
            wb=load_workbook(BytesIO(raw),read_only=True,data_only=True)
            try:
                sheets=[]
                for sheet in wb:
                    if (sheet.max_column or 0)>256:raise ValueError("单表最多预览 256 列")
                    rows=[[str(v or "")[:120] for v in row] for row in sheet.iter_rows(max_row=30,values_only=True)]
                    sheets.append({"name":sheet.title,"rows":rows})
                return {"sheets":sheets,"aliases":ALIASES}
            finally: wb.close()
        except Exception as exc:
            raise HTTPException(400,"无法预览 Excel："+str(exc)[:160]) from exc
        finally: file.file.close()

    @api.get("/cases/{id}/pair-options")
    def options(id:str):
        with store.connect() as db:
            case=get_case(db,id)
            result={}
            for side,slot in (("base","招标清单"),("offer","报价清单")):
                f=active(case,slot)
                result[side]=[{"sheet":r["sheet"],"row":r["row"],"label":" / ".join(r["values"].get(k,"") for k in ("分部","编码","名称","特征"))}
                              for r in parsed(db,f)["rows"]] if f else []
            return result

    @api.post("/cases/{id}/pairs")
    def pair(id:str,change:Pair):
        def apply(db,case):
            if not change.owner.strip():raise HTTPException(400,"请填写配对人")
            if any(c["status"]=="待新版清单" for c in case["changes"]): raise HTTPException(409,"请先补齐新版清单")
            record={"id":uuid4().hex,"owner":change.owner.strip()}
            for side,slot in (("base","招标清单"),("offer","报价清单")):
                f=active(case,slot)
                ref=getattr(change,side).model_dump()
                if not f or not any((r["sheet"],r["row"])==(ref["sheet"],ref["row"]) for r in parsed(db,f)["rows"]):
                    raise HTTPException(400,"选择的行在当前版本不存在")
                record[side+"_file"]=f["id"]
                record[side]=ref
            pairs=case.setdefault("pairs",[])
            current=[p for p in pairs if (p["base_file"],p["offer_file"])==(record["base_file"],record["offer_file"])]
            if any(p["base"]==record["base"] and p["offer"]==record["offer"] for p in current):return False
            if any(p["base"]==record["base"] or p["offer"]==record["offer"] for p in current):
                raise HTTPException(409,"这行已有人工配对，请先撤销旧配对")
            pairs.append(record)
            refresh(db,case)
        return mutate(id,change.version,apply)

    @api.delete("/cases/{id}/pairs/{pid}")
    def undo(id:str,pid:str,version:int):
        def apply(db,case):
            pairs=case.get("pairs",[])
            p=next((p for p in pairs if p["id"]==pid),None)
            if not p:raise HTTPException(404,"配对不存在")
            pairs.remove(p)
            refresh(db,case)
        return mutate(id,version,apply)
