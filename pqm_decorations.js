/* Initialize the static decorations with the authorized shell. */
(async()=>{
  if(!await window.PqmBoot?.afterAuthorization())return;
  const load=url=>new Promise(resolve=>{
    const script=document.createElement('script');script.src=url;script.dataset.pqmOptional='';
    script.onload=()=>resolve(true);script.onerror=()=>resolve(false);document.head.append(script);
  });
  if(!await load("/halloween_season.js?sha256=ad799ef80123f8df49b8c5b7f0240a47344a1a4298cadde18e99723320fa53ff"))return;
  if(!await load("/halloween.js?sha256=275be90fa75cf84a4157379e9ff6365414aa53ae82649b3498625077a8010e92"))return;
  void load("/pqm_winter.js?sha256=a4a8350d3d84103bf1cc334da45036559f9ad7a64f5c7ebc624cd591f4f74c2e");
  if(await window.PqmBoot.afterForeground())void load("/halloween_motion.js?sha256=b36d2168158297e46f33ee7589bafedd14b1c00a56efcc3cdf2cb30f9af5bd34");
})();
