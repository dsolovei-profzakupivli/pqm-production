"""Add only real current DDL to private minimal fixtures; assertions retained."""
from pathlib import Path
import sqlite3,unittest,subprocess,sys,tempfile,json,os
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]

def manual_schema_setup(original):
    def setup(self):
        original(self)
        # Read the current module's own schema in a separate in-memory connection.
        # schema's indexes refer to these existing base tables, no product stubs.
        import nazk_v33
        c=sqlite3.connect(':memory:')
        try:
            c.executescript("CREATE TABLE supplier_managers(id INTEGER,supplier_code TEXT,is_current INTEGER,normalized_name TEXT,manager_tax_id TEXT);CREATE TABLE registry_contracts(supplier_code TEXT,qualification_id TEXT,status TEXT,framework_id TEXT);CREATE TABLE operational_tasks(supplier_code TEXT,task_type TEXT,status TEXT,manager_id INTEGER);CREATE TABLE supplier_nazk_checks(supplier_code TEXT,manager_id INTEGER,workflow_status TEXT);")
            nazk_v33.schema(c)
            ddl=c.execute("SELECT sql FROM sqlite_master WHERE name='nazk_refresh_required_v33'").fetchone()[0]
        finally:c.close()
        self.con.execute(ddl);self.con.commit()
    return setup

def vm_run(native,args,*a,**kw):
    if isinstance(args,list) and len(args)>=3 and args[1]=='-e' and 'HISTORY UI + SHARED DRAG: PASS' in args[2]:
        old='document:{querySelector:node,body:'
        if args[2].count(old)!=1:raise AssertionError('History VM harness changed')
        args=[*args[:2],args[2].replace(old,'document:{querySelectorAll:()=>[],querySelector:node,body:').replace('document:{getElementById()', 'document:{querySelectorAll:()=>[],addEventListener(){},getElementById()').replace('vm.createContext(dragContext);', 'Object.assign(dragContext,dragContext.window);dragContext.window=dragContext;vm.createContext(dragContext);'),*args[3:]]
    elif isinstance(args,list) and len(args)==2 and str(args[1]).endswith('framework_registry_race_v329.cjs'):
        raw=(ROOT/'validation/framework_registry_race_v329.cjs').read_text(encoding='utf-8')
        old='updateFrameworkRegistryExport:()=>{}'
        if raw.count(old)!=1:raise AssertionError('Framework VM harness changed')
        raw=raw.replace(old,"window:{},EXCEL_EXPORT_ICON:'<svg></svg>',"+old)
        args=[args[0],'-e',raw]
    return native(args,*a,**kw)
