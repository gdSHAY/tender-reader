"""Serve physical review pages using the bounding boxes retained during import."""
from io import BytesIO

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from .parser import render
from .workbench import PDF, get_case, parsed, scoped_file


def router(store):
    api = APIRouter(prefix="/api/evidence")

    def page_data(db,cid,fid,number):
        file=scoped_file(get_case(db,cid),fid)
        if file["slot"] not in PDF:raise HTTPException(400,"此附件为 Excel，请打开原表核查")
        pages=parsed(db,file)
        if not 1<=number<=len(pages):raise HTTPException(404,"原件没有该物理页")
        return file,pages[number-1],len(pages)

    @api.get("/{cid}/{fid}/{number}")
    def page(cid:str,fid:str,number:int):
        with store.connect() as db:
            file,page,count=page_data(db,cid,fid,number)
            return {"name":file["name"],"version":file["version"],"pages":count,"width":page["width"],
                    "height":page["height"],"lines":page["lines"],"method":page["method"]}

    @api.get("/{cid}/{fid}/{number}/image")
    def image(cid:str,fid:str,number:int):
        with store.connect() as db:
            file,page,_=page_data(db,cid,fid,number)
            raw=db.execute("SELECT content FROM review_blobs WHERE hash=?",(file["hash"],)).fetchone()[0]
        scale=min(1.6,1800/max(page["width"],1),2300/max(page["height"],1))
        result=render(raw,number,scale=scale)
        buf=BytesIO();result.save(buf,format="PNG");result.close()
        return Response(buf.getvalue(),media_type="image/png")
    return api
