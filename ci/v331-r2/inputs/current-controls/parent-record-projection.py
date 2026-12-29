def record_projection(con,record,**metadata):
    item=project_decree_fields(record)
    item.update(metadata)
    item['basis_date']=nazk_v33.basis_date(item)
    item['basis_number']=item.get('court_case_number')if nazk_v33.day(item.get('sentence_date'))else item.get('decree_number')
    return item
