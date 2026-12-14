import {test} from 'node:test';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
import {adapt} from '../skills/narae-gyomu-edufine/scripts/adapt-school-browser.mjs';
import {readFile} from 'node:fs/promises';

test('only the verified K-Edufine grid entry opens the list', async()=>{
  const mod=pathToFileURL(resolve(process.env.NARAE_GYOMU_SRC,'school-browser.mjs'));
  const code=await readFile(mod,'utf8');
  assert.equal(adapt(code),code);
  const {SchoolBrowser,finalOperation}=await import(mod);
  assert.equal(finalOperation('공람완료'),'unsupported');
  const browser=new SchoolBrowser();
  await browser.start({headed:false});
  try{
    const root='mainframe.MainVFrameSet.TopFrame.form.pdvMegaMenu';
    const group=root+'.form.grdMega_A00AAB0103';
    const grid=('<div id="'+root+'"><div id="'+group+'"><div id="'+group+'.head.gridrow_-1.cell_-1_0:text">공람</div>'+
      ['공람대기','공람완료','공람지정','공람이력'].map((label,i)=>{
        const id=group+'.body.gridrow_'+i+'.cell_'+i+'_0';
        return '<div class="GridCellControl" id="'+id+'"><div class="nexacontentsbox" id="'+id+':text">'+label+'</div></div>';
      }).join('')+'</div></div>');
    const fixture='<meta charset="utf-8">'+grid+'<button>공람완료</button><button>공람확인</button><button>삭제</button><button>발송</button><div role="menuitem">공람완료</div><div>공람완료</div><div id="result"></div><script>document.addEventListener("click",e=>document.getElementById("result").textContent=e.target.id||"wrong")</script>';
    // Every navigation is intercepted. This fixture does not connect to the site.
    await browser.page.route('**/*',route=>route.fulfill({status:200,contentType:'text/html; charset=utf-8',body:fixture}));
    const target=group+'.body.gridrow_1.cell_1_0:text';
    for(const url of ['https://example.invalid/main.do','https://klef.cbe.go.kr/other.do','https://klef.cbe.go.kr/main.do']){
      await browser.page.goto(url);
      const snap=()=>browser.snapshot({selector:'div.nexacontentsbox,button,div[role=menuitem],body>div:not([id])'});
      const reject=async e=>assert.rejects(browser.execute({action:'click',ref:e.ref}),err=>err.code==='UNSUPPORTED_FINAL_ACTION');
      let s=await snap();
      for(const e of s.elements.filter(e=>e.id!==target && ['공람완료','공람확인','삭제','발송'].includes(e.label)))await reject(e);
      assert.equal(await browser.page.locator('#result').textContent(),'');
      const entry=s.elements.find(e=>e.id===target);
      if(!url.endsWith('klef.cbe.go.kr/main.do')) {await reject(entry);continue;}
      const header=browser.page.locator('[id$="cell_-1_0:text"]');
      await header.evaluate(e=>e.innerText='다른 메뉴');
      await reject(entry);
      await header.evaluate(e=>e.innerText='공람');
      s=await snap();
      await browser.execute({action:'click',ref:s.elements.find(e=>e.id===target).ref});
      assert.equal(await browser.page.locator('#result').textContent(),target);
    }
  } finally {await browser.browser.close();}
});
