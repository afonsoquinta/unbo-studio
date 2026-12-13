from playwright.sync_api import sync_playwright
from pathlib import Path
import json,os
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.getenv('CHROME_PATH'),args=['--no-sandbox'] if os.getenv('CHROME_PATH') else [])
 t=b.new_page(viewport={'width':1400,'height':1000})
 t.goto('https://www.instagram.com/unbo.studio/',wait_until='domcontentloaded',timeout=30000)
 t.wait_for_timeout(6500)
 print(t.url.split("?")[0],t.title()[:90],t.locator("body").inner_text()[:100])
 t.wait_for_timeout(3500)
 if t.url.split('?')[0].rstrip('/')!='https://www.instagram.com/unbo.studio': raise RuntimeError('Profile unavailable')
 ids=t.evaluate(r"""()=>[...new Set(Array.from(document.links,a=>{
 const r=a.getBoundingClientRect(), m=a.pathname.match(/^\/(?:unbo\.studio\/)?(?:p|reel)\/([\w-]+)\/?$/);
 return a.hostname==="www.instagram.com" && m && r.width>50 && r.height>50 && a.querySelector('img') ? {id:m[1],y:Math.round(r.top),x:r.left}:null
 }).filter(Boolean).sort((a,b)=>a.y-b.y||a.x-b.x).map(e=>e.id))]""")
 b.close()
 if not ids: raise RuntimeError('Grid unavailable')
 print(ids)
 Path('order.tmp').write_text(json.dumps({'account':'unbo.studio','ids':ids}))
 Path('order.tmp').replace('order.json')
