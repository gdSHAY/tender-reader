"""Optional in-process public notice sync and delivery, enabled explicitly by the user."""
import base64
import hashlib
import hmac
import http.client
import json
import re
import threading
import time
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, SecretStr

from . import radar_sources
from .edition_operations import subscription_match_sql, subscription_rows
from .radar import sync_public
from .workbench import Edition


class Schedule(BaseModel):
    enabled: bool
    minutes: int = Field(ge=5,le=1440)
    revision: int = Field(ge=0)


class Notification(BaseModel):
    enabled: bool
    revision: int = Field(ge=0)
    webhook: SecretStr = SecretStr("")
    signing_key: SecretStr = SecretStr("")
    clear: bool = False


def provider(url):
    parts=urlsplit(url)
    if parts.scheme!="https" or parts.fragment:
        raise ValueError
    targets={
        "qyapi.weixin.qq.com":("/cgi-bin/webhook/send","key","企业微信"),
        "oapi.dingtalk.com":("/robot/send","access_token","钉钉"),
    }
    if parts.netloc in targets:
        path,field,label=targets[parts.netloc]
        if parts.path==path and re.fullmatch(field+r"=[A-Za-z0-9_-]{16,128}",parts.query):
            return label
    if parts.netloc=="open.feishu.cn" and not parts.query and re.fullmatch(r"/open-apis/bot/v2/hook/[A-Za-z0-9-]{20,90}",parts.path):
        return "飞书"
    raise ValueError


def protect(text):
    # The packaged Windows app stores credentials encrypted for the current OS account.
    if not text:
        return b""
    try:
        import win32crypt
        return win32crypt.CryptProtectData(text.encode(),"TenderReader notice robot",None,None,None,1)
    except (ImportError,OSError) as exc:
        raise HTTPException(422,"保存机器人凭据需要 Windows 用户凭据保护服务") from exc


def unprotect(blob):
    if not blob:
        return ""
    import win32crypt
    return win32crypt.CryptUnprotectData(blob,None,None,None,1)[1].decode()


def safe_public(url):
    try:
        p=urlsplit(url)
        return (p.scheme=="https" and p.netloc in {urlsplit(s[1]).netloc for s in radar_sources.SOURCES.values()}
                and bool(p.path) and not p.query and not p.fragment)
    except ValueError:
        return False


def send_notice(url,secret,title,official_url):
    brand=provider(url)
    if not safe_public(official_url):
        raise ValueError("公告链接无效")
    # Do not include comparison notes, project names, procurement attachments or subscriptions.
    text=" ".join(title.split())[:440]+"\n"+official_url
    if len(text.encode())>2000:
        raise ValueError("公开公告文本超过上限")
    parts=urlsplit(url)
    query=parts.query
    if brand=="飞书":
        body={"msg_type":"text","content":{"text":text}}
        if secret:
            stamp=str(int(time.time()))
            sig=base64.b64encode(hmac.digest((stamp+"\n"+secret).encode(),b"","sha256")).decode()
            body.update(timestamp=stamp,sign=sig)
    else:
        body={"msgtype":"text","text":{"content":text}}
        if brand=="钉钉" and secret:
            stamp=str(int(time.time()*1000))
            sig=base64.b64encode(hmac.digest(secret.encode(),(stamp+"\n"+secret).encode(),"sha256")).decode()
            query+="&"+urlencode({"timestamp":stamp,"sign":sig})
    path=parts.path+("?"+query if query else "")
    conn=http.client.HTTPSConnection(parts.netloc,timeout=8)
    try:
        conn.request("POST",path,body=json.dumps(body,ensure_ascii=False).encode(),
                     headers={"Content-Type":"application/json; charset=utf-8"})
        resp=conn.getresponse()
        raw=resp.read(32768)
        if resp.status!=200:
            return "拒收 HTTP "+str(resp.status)
        data=json.loads(raw)
        code=data.get("errcode",data.get("code",data.get("StatusCode")))
        if code in (0,"0"):
            return "已送达"
        return "机器人未接受（请检查地址、签名或关键词）"
    finally:
        conn.close()


class RadarAutomation:
    def __init__(self,store):
        self.store=store
        self.halt=threading.Event()
        self.wake=threading.Event()
        self.thread=None
        self.busy=threading.Lock()
        with store.connect() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS radar_auto_schedule(
                singleton INTEGER PRIMARY KEY,enabled INTEGER,minutes INTEGER,revision INTEGER,
                next_run INTEGER,last_run INTEGER,status TEXT);
              INSERT OR IGNORE INTO radar_auto_schedule VALUES(1,0,60,0,0,0,'尚未运行');
              CREATE TABLE IF NOT EXISTS radar_auto_channels(
                edition TEXT PRIMARY KEY,enabled INTEGER DEFAULT 0,revision INTEGER DEFAULT 0,
                brand TEXT DEFAULT '',destination TEXT DEFAULT '',hook BLOB,signing BLOB,
                cursor INTEGER DEFAULT 0,status TEXT DEFAULT '尚未发送');
              INSERT OR IGNORE INTO radar_auto_channels(edition) VALUES('engineering'),('general');
              CREATE TABLE IF NOT EXISTS radar_auto_queue(
                edition TEXT,destination TEXT,notice_id TEXT,title TEXT,url TEXT,
                PRIMARY KEY(edition,destination,notice_id));
              CREATE TABLE IF NOT EXISTS radar_auto_deliveries(
                destination TEXT,notice_id TEXT,status TEXT,stamp INTEGER,PRIMARY KEY(destination,notice_id));
            """)

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.halt.clear()
        self.thread=threading.Thread(target=self._loop,name="public-notice-radar",daemon=True)
        self.thread.start()

    def stop(self):
        self.halt.set()
        self.wake.set()
        if self.thread:
            self.thread.join()

    def _loop(self):
        while not self.halt.is_set():
            self.wake.clear()
            try:
                self.tick()
            except Exception:
                # Errors must not expose robot URLs, signing keys or raw request bodies.
                with self.store.connect() as db:
                    db.execute("UPDATE radar_auto_schedule SET status=? WHERE singleton=1",
                               ("后台检查未完成，下次继续",))
            self.wake.wait(20)

    def tick(self):
        if not self.busy.acquire(blocking=False):
            return
        try:
            now=int(time.time())
            with self.store.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                due=db.execute("SELECT minutes,revision FROM radar_auto_schedule WHERE enabled=1 AND next_run<=?",(now,)).fetchone()
                if due:
                    db.execute("UPDATE radar_auto_schedule SET next_run=?,last_run=?,status='同步中' WHERE singleton=1",
                               (now+due[0]*60,now))
            if due:
                try:
                    info=sync_public(self.store)
                    status=f"成功 {info['success']}/{info['channels']} 个渠道，新增 {info['added']} 条"
                    if not info["success"]:
                        status="来源均暂不可用，缓存已保留"
                except HTTPException as exc:
                    status="已有同步在运行，本轮已合并" if exc.status_code==409 else "本轮同步失败"
                except Exception:
                    status="本轮同步失败，稍后按计划重试"
                with self.store.connect() as db:
                    db.execute("UPDATE radar_auto_schedule SET status=? WHERE revision=? AND last_run=?",
                               (status,due[1],now))
            for edition in ("engineering","general"):
                if self.halt.is_set():
                    break
                self._enqueue(edition)
                for _ in range(3):
                    if self.halt.is_set() or not self._deliver_one(edition):
                        break
        finally:
            self.busy.release()

    def _enqueue(self,edition):
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            config=db.execute("SELECT cursor,destination FROM radar_auto_channels WHERE edition=? AND enabled=1",(edition,)).fetchone()
            if not config:
                return
            cursor,dest=config
            high=db.execute("SELECT coalesce(max(rowid),0) FROM radar_notices").fetchone()[0]
            if high<=cursor:
                return
            end=min(high,cursor+500)
            sql,args=subscription_match_sql(subscription_rows(db,edition),(cursor,end))
            if sql:
                for nid,title,url in db.execute("SELECT DISTINCT id,title,url FROM ("+sql+")",args):
                    if safe_public(url):
                        db.execute("INSERT OR IGNORE INTO radar_auto_queue VALUES(?,?,?,?,?)",(edition,dest,nid,title,url))
            db.execute("UPDATE radar_auto_channels SET cursor=? WHERE edition=?",(end,edition))

    def _deliver_one(self,edition):
        now=int(time.time())
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("""SELECT q.notice_id,q.title,q.url,c.destination,c.hook,c.signing
               FROM radar_auto_channels c JOIN radar_auto_queue q ON q.edition=c.edition AND q.destination=c.destination
               WHERE c.edition=? AND c.enabled=1 ORDER BY q.rowid LIMIT 1""",(edition,)).fetchone()
            if not row:
                return False
            nid,title,url,dest,hook,signing=row
            inserted=db.execute("INSERT OR IGNORE INTO radar_auto_deliveries VALUES(?,?,'送达待核',?)",(dest,nid,now)).rowcount
            db.execute("DELETE FROM radar_auto_queue WHERE edition=? AND destination=? AND notice_id=?",(edition,dest,nid))
            if not inserted:
                prior=db.execute("SELECT status FROM radar_auto_deliveries WHERE destination=? AND notice_id=?",(dest,nid)).fetchone()[0]
                db.execute("UPDATE radar_auto_channels SET status=? WHERE edition=?",("同一机器人 · "+prior,edition))
                return True
            db.execute("UPDATE radar_auto_channels SET status='送达待核' WHERE edition=?",(edition,))
        try:
            hook_url=unprotect(hook)
            sig=unprotect(signing)
        except Exception:
            outcome="凭据无法读取，请在当前 Windows 账户重新设置"
        else:
            try:
                outcome=send_notice(hook_url,sig,title,url)
            except Exception:
                outcome="送达待核，请查看群消息或网络设置"
        # Claimed before the POST. A crash or ambiguous timeout never resends the identical notice.
        with self.store.connect() as db:
            db.execute("UPDATE radar_auto_deliveries SET status=? WHERE destination=? AND notice_id=?",(outcome,dest,nid))
            db.execute("UPDATE radar_auto_channels SET status=? WHERE edition=? AND destination=?",(outcome,edition,dest))
        return True

    def info(self,edition):
        with self.store.connect() as db:
            db.execute("BEGIN")
            cfg=db.execute("SELECT enabled,minutes,revision,next_run,last_run,status FROM radar_auto_schedule").fetchone()
            channel=db.execute("SELECT enabled,revision,brand,status,destination FROM radar_auto_channels WHERE edition=?",(edition,)).fetchone()
            num=db.execute("SELECT count(*) FROM radar_auto_queue WHERE edition=?",(edition,)).fetchone()[0]
        return {"schedule":dict(zip(("enabled","minutes","revision","next_run","last_run","status"),cfg)),
                "channel":{"enabled":bool(channel[0]),"revision":channel[1],"brand":channel[2],
                           "status":channel[3],"configured":bool(channel[4]),"pending":num}}

    def router(self):
        api=APIRouter(prefix="/api/radar/automation")

        @api.get("/{edition}")
        def settings(edition:Edition):
            return self.info(edition)

        @api.put("/{edition}/schedule")
        def schedule(edition:Edition,change:Schedule):
            with self.store.connect() as db:
                updated=db.execute("""UPDATE radar_auto_schedule SET enabled=?, minutes=?,revision=revision+1,
                           next_run=?,status=? WHERE revision=?""",(change.enabled,change.minutes,
                           int(time.time())+60*change.minutes if change.enabled else 0,
                           "等待计划运行" if change.enabled else "已停用",change.revision))
                if not updated.rowcount:
                    raise HTTPException(409,"定时设置已变化，请刷新")
            self.wake.set()
            return self.info(edition)

        @api.put("/{edition}/channel")
        def notification(edition:Edition,change:Notification):
            hook=change.webhook.get_secret_value().strip()
            sign=change.signing_key.get_secret_value().strip()
            if len(hook)>400 or len(sign)>300 or change.clear and (hook or sign or change.enabled):
                raise HTTPException(422,"机器人配置不完整")
            if hook:
                try:brand=provider(hook)
                except ValueError:raise HTTPException(422,"请使用企业微信、钉钉或飞书的官方机器人 Webhook 地址")
            with self.store.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                active,version,dest,old_brand=db.execute("""SELECT enabled,revision,destination,brand
                      FROM radar_auto_channels WHERE edition=?""",(edition,)).fetchone()
                if change.revision!=version:
                    raise HTTPException(409,"机器人设置已变化，请刷新")
                if change.clear:
                    db.execute("""UPDATE radar_auto_channels SET enabled=0,hook=NULL,signing=NULL,
                               destination='',brand='',status='已清除',revision=revision+1 WHERE edition=?""",(edition,))
                    db.execute("DELETE FROM radar_auto_queue WHERE edition=?",(edition,))
                else:
                    if not hook and not dest and (sign or change.enabled):
                        raise HTTPException(422,"请先填写官方机器人地址")
                    if sign and (brand if hook else old_brand)=="企业微信":
                        raise HTTPException(422,"企业微信群机器人无需单独签名密钥")
                    new_dest=hashlib.sha256(hook.encode()).hexdigest() if hook else dest
                    if hook:
                        db.execute("UPDATE radar_auto_channels SET hook=?,signing=?,destination=?,brand=? WHERE edition=?",
                                   (protect(hook),protect(sign),new_dest,brand,edition))
                    elif sign:
                        db.execute("UPDATE radar_auto_channels SET signing=? WHERE edition=?",(protect(sign),edition))
                    if new_dest!=dest or change.enabled!=bool(active):
                        db.execute("DELETE FROM radar_auto_queue WHERE edition=?",(edition,))
                        db.execute("UPDATE radar_auto_channels SET cursor=(SELECT coalesce(max(rowid),0) FROM radar_notices) WHERE edition=?",(edition,))
                    status="等待新命中公告" if change.enabled else "已停用"
                    db.execute("UPDATE radar_auto_channels SET enabled=?,revision=revision+1,status=? WHERE edition=?",
                               (change.enabled,status,edition))
            self.wake.set()
            return self.info(edition)
        return api
