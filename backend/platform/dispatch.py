"""Persistent database outbox. Unclaimed broker deliveries expire and are republished."""
import os
import time

from .store import connect


def recover(c):
    c.execute("""update processing_attempts set ended=now(),outcome='lease expired'
                  where ended is null and item in (select id from batch_items where state='running' and lease<now())""")
    c.execute("""update batch_items set state=case when tries>=3 then 'failed' else 'queued' end,
                  error='Worker lease expired',lease=null where state='running' and lease<now()""")
    return c.execute("""with ready as (
        select i.id from batch_items i join batch_jobs j on i.job=j.id
        where not j.cancelled and i.state='queued' and (i.lease is null or i.lease<now())
        order by i.created limit 128 for update of i skip locked)
        update batch_items set lease=now()+interval '90 seconds'
        from ready where batch_items.id=ready.id returning batch_items.id,stage""").fetchall()


def expire(c):
    days = int(os.getenv("RETENTION_DAYS","30"))
    if days<1:
        raise ValueError("Invalid retention")
    c.execute("delete from sessions where expires<now()")
    c.execute("""delete from batch_jobs where created < now()-make_interval(days=>%s)
                 and not exists(select 1 from batch_items where job=batch_jobs.id and state in ('queued','running'))""",(days,))
    c.execute("""delete from files where created<now()-make_interval(days=>%s)
                and not exists(select 1 from batch_items where source=files.id)
                and not exists(select 1 from batch_jobs where manifest=files.id)
                and not exists(select 1 from export_jobs where artifact=files.id)""",(days,))
    c.execute("delete from studies where not exists(select 1 from batch_items where study=studies.id)")
    c.execute("delete from patients where not exists(select 1 from studies where patient=patients.id)")


if __name__=="__main__":
    from .jobs import process
    last = 0
    while True:
        try:
            with connect() as c:
                if time.time()-last>3600:
                    expire(c)
                    last=time.time()
                deliveries=recover(c)
            for row in deliveries:
                process.apply_async(args=[str(row["id"]),row["stage"]],queue="reports" if row["stage"]=="sync" else row["stage"])
            time.sleep(.3)
        except Exception as exc:
            print("Dispatcher retry",type(exc).__name__,flush=True)
            time.sleep(3)
