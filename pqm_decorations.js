/* Start the existing decorations after foreground reads. */
(async()=>{
  if(!await window.PqmBoot?.afterForeground())return;
  const urls=["/halloween_season.js?sha256=ad799ef80123f8df49b8c5b7f0240a47344a1a4298cadde18e99723320fa53ff", "/halloween.js?sha256=275be90fa75cf84a4157379e9ff6365414aa53ae82649b3498625077a8010e92", "/halloween_motion.js?sha256=b36d2168158297e46f33ee7589bafedd14b1c00a56efcc3cdf2cb30f9af5bd34", "/pqm_winter.js?sha256=aaf2529dd4f07c2c08a5ac82355e73eb730b506bda527b7a7c545d3c856eb073"];
  for(const url of urls){
    const ok=await new Promise(resolve=>{
      const script=document.createElement('script');script.src=url;script.dataset.pqmOptional='';
      script.onload=()=>resolve(true);script.onerror=()=>resolve(false);document.head.append(script);
    });
    if(!ok)break;
  }
})();
