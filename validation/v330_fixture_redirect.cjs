// Read-only canonical fixture reuse; verify bytes, never copy or modify it.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const read=fs.readFileSync;
const source='D:/AI/Codex/Projects/pqm-sandbox-v328-r3-analysis-20261208/repo/validation/fixtures/supplier_classification_parent_6b9830b.json';
const target=path.resolve(__dirname,'fixtures/supplier_classification_parent_6b9830b.json');
fs.readFileSync=function(file,options){
  if(typeof file==='string'&&path.resolve(file)===target){
    // Linux acceptance can stage this one exact blob locally; Windows reuses
    // the existing canonical fixture without another copy.
    const raw=read(fs.existsSync(target)?target:source);
    if(crypto.createHash('sha256').update(raw).digest('hex')!=='be28d61fbd34ae1a053a5150c5f9c7cad3d8f8cb12222a5a690859eb2132ebf8')throw Error('Canonical fixture hash mismatch');
    return typeof options==='string'?raw.toString(options):options?.encoding?raw.toString(options.encoding):raw;
  }
  return read.apply(this,arguments);
};
