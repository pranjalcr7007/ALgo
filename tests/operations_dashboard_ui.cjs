const {chromium}=require('playwright');
const fs=require('node:fs');
const path=require('node:path');

(async()=>{
  const browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});
  const output=path.resolve('runtime/rupeezy/dashboard/screenshots');
  fs.mkdirSync(output,{recursive:true,mode:0o700});
  const errors=[];
  const page=await browser.newPage({viewport:{width:1440,height:1000}});
  page.on('pageerror',error=>errors.push(error.message));
  const response=await page.goto('http://127.0.0.1:8767/');
  if(!response.ok())throw Error('Dashboard unavailable');
  await page.locator('#metrics .metric').first().waitFor();
  if(!(await page.locator('.connection').innerText()).includes('Desk connected'))throw Error('Status failed');
  await page.screenshot({path:path.join(output,'desktop.png'),fullPage:true});
  for(const view of ['portfolio','readiness','strategy','activity','overview']){
    await page.locator(`[data-view="${view}"]`).click();
    if(!(await page.locator(`#view-${view}`).isVisible()))throw Error('Navigation failed: '+view);
  }
  if(!(await page.getByRole('button',{name:'Start live trading'}).isDisabled()))throw Error('Live control unexpectedly enabled');
  await page.locator('[data-action="paper_demo"]').click();
  await page.locator('#confirm-dialog[open]').waitFor();
  await page.locator('.dialog-actions button[value="cancel"]').click();
  if(await page.locator('#confirm-dialog').isVisible())throw Error('Dialog did not cancel');
  for(const width of [390,320]){
    await page.setViewportSize({width,height:844});
    await page.waitForTimeout(100);
    if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)){
      const overflow=await page.evaluate(()=>[...document.querySelectorAll('.sidebar,.metrics,.metric,.metric-value,.page-heading,.topbar,.overview-grid,.table-wrap,footer')].map(e=>({tag:e.className,left:e.getBoundingClientRect().left,right:e.getBoundingClientRect().right,scroll:e.scrollWidth,width:e.clientWidth})).filter(e=>e.right>innerWidth||e.scroll>e.width));
      throw Error('Page overflow at '+width+': '+JSON.stringify(overflow));
    }
    if(await page.locator('.metric-value').evaluateAll(nodes=>nodes.some(n=>n.scrollWidth>n.clientWidth)))throw Error('Metric overflow at '+width);
    await page.screenshot({path:path.join(output,`mobile-${width}.png`),fullPage:true});
    await page.locator('[data-view="readiness"]').click();
    if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('Readiness overflow at '+width);
    await page.locator('[data-view="overview"]').click();
  }
  if(process.argv.includes('--exercise-paper')){
    await page.setViewportSize({width:1440,height:1000});
    await page.locator('[data-action="paper_demo"]').click();
    await page.locator('#confirm-dialog[open]').waitFor();
    await page.locator('.dialog-actions button[value="confirm"]').click();
    let completed=false;
    for(let attempt=0;attempt<40;attempt++){
      const result=await page.request.get('http://127.0.0.1:8767/api/status');
      const status=await result.json();
      const job=status.jobs.find(j=>j.action==='paper_demo');
      if(job?.status==='failed')throw Error('Paper control failed');
      if(job?.status==='complete'){completed=true;break;}
      await page.waitForTimeout(500);
    }
    if(!completed)throw Error('Paper control did not complete');
  }
  if(errors.length)throw Error(errors.join('\n'));
  console.log(JSON.stringify({desktop:'1440x1000',mobile:['390x844','320x844'],navigation:'passed',confirmation:'passed',paper_control_exercised:process.argv.includes('--exercise-paper'),live_locked:true,page_errors:errors,screenshots:output},null,2));
  await browser.close();
})().catch(error=>{console.error(error);process.exit(1);});
