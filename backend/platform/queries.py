def records(c,org,limit=100,offset=0,query="",study=None):
    rows=c.execute("""select i.id,i.job,i.study,i.locator,i.state,i.stage,i.metadata,i.error,i.created,
       i.source,f.name,f.digest, j.kind,s.study_id,s.accession,s.study_uid,p.external_id,
       e.fields,e.missing,e.confidence,e.status,r.method,r.id report_id,im.quality,m.result,m.id prediction_id,v.digest model_version,
       qa.assessment,x.artifact
       from batch_items i join batch_jobs j on j.id=i.job
       left join files f on f.id=i.source left join studies s on s.id=i.study
       left join patients p on p.id=s.patient left join reports r on r.item=i.id
       left join extraction_results e on e.report=r.id left join mri_images im on im.item=i.id
       left join mri_analyses m on m.image=im.id left join model_versions v on v.id=m.model
       left join judge_evaluations qa on qa.analysis=m.id left join export_jobs x on x.item=i.id
       where j.org=%s and i.state<>'expanded' and j.kind<>'export'
       and (%s::uuid is null or i.study=%s)
       and (%s='' or concat_ws(' ',p.external_id,s.study_id,s.accession,s.study_uid,i.id,f.name,
                         i.metadata->>'patient_id',i.metadata->>'study_id') ilike %s)
       order by i.created desc,i.id limit %s offset %s""",
       (org,study,study,query,"%"+query+"%",limit,offset)).fetchall()
    from .review_flagging import public_review_result
    return [
        {**row, "result": public_review_result(row["result"])}
        if row["result"] is not None
        else row
        for row in rows
    ]


def batches(c,org):
    return c.execute("""select j.id,j.kind,j.created,j.cancelled,
        count(*) filter(where i.state!='expanded') total,
        count(*) filter(where i.state='done') completed,
        count(*) filter(where i.state='failed') failed,
        count(*) filter(where i.state='duplicate') duplicates,
        count(*) filter(where i.state in ('running','queued')) pending,
        max(x.artifact::text) artifact
        from batch_jobs j join batch_items i on i.job=j.id
        left join export_jobs x on x.item=i.id where j.org=%s
        group by j.id order by j.created desc limit 100""",(org,)).fetchall()
