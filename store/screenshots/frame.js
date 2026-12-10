// node frame.js in.png out.png "Caption" "Sub caption"
const { chromium } = require('playwright'); const fs=require('fs');
(async()=>{const [,,inp,out,cap,sub]=process.argv;
const b64=fs.readFileSync(inp).toString('base64');
const html=`<html><head><style>
body{margin:0;width:1080px;height:1920px;background:linear-gradient(160deg,#4338CA,#1E1B6B);font-family:Inter;overflow:hidden;position:relative}
.cap{position:absolute;top:96px;left:60px;right:60px;text-align:center;color:#fff;font-size:68px;font-weight:800;letter-spacing:-1px;line-height:1.1}
.sub{position:absolute;top:200px;left:80px;right:80px;text-align:center;color:#FBBF24;font-size:38px;font-weight:600}
.ph{position:absolute;left:50%;transform:translateX(-50%);top:320px;border-radius:44px;overflow:hidden;box-shadow:0 30px 80px rgba(0,0,0,.45);border:10px solid #0f0d3a}
.ph img{display:block;height:1560px}
</style></head><body><div class="cap">${cap}</div><div class="sub">${sub||''}</div><div class="ph"><img src="data:image/png;base64,${b64}"></div></body></html>`;
const br=await chromium.launch();const p=await br.newPage({viewport:{width:1080,height:1920}});
await p.setContent(html);await p.waitForTimeout(200);await p.screenshot({path:out});await br.close();})();
