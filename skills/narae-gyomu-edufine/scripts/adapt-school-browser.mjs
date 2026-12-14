/** Link one verified list menu to the Narae Gyomu browser. Preview by default. */
import {readFile, writeFile, copyFile, access} from 'node:fs/promises';
import {constants} from 'node:fs';
import {resolve,join,basename} from 'node:path';
import {fileURLToPath} from 'node:url';

const original="      const navigation = /^(treeitem|tab|menuitem)$/.test(entry.role);";
const updated=[
"      const listMenu = entry.label === '공람완료' && entry.tag === 'div' && !entry.disabled &&",
"        await this.ref(command.ref).locator.evaluate(completedListCell);",
"      const navigation = entry.label === '공람완료' ? listMenu : /^(treeitem|tab|menuitem)$/.test(entry.role);"
].join('\n');
const declaration="import {completedListCell} from './circulation-navigation.mjs';";

export function adapt(source) {
  const eol=source.includes('\r\n')?'\r\n':'\n';
  const text=source.replace(/\r\n/g,'\n');
  if(!text.includes("if (operation === 'unsupported')") ||
     !text.includes('const operation = navigation ? null : finalOperation(entry.label);') ||
     !text.includes('공람확인|공람완료|발송|전송|삭제')) throw Error('Unrecognized final-action checks');
  if(text.startsWith(declaration+'\n') && text.includes(updated)) return source;
  if(text.includes('completedListCell') || text.split(original).length!==2) throw Error('Unknown browser version');
  return (declaration+'\n'+text.replace(original,updated)).replace(/\n/g,eol);
}

async function main([src,flag,backup]) {
  if(!src || basename(src)!=='src' || (flag && flag!=='--apply') || (flag && !backup))
    throw Error('Expected Narae Gyomu src directory [--apply new-backup-file]');
  const file=join(src,'school-browser.mjs'), dest=join(src,'circulation-navigation.mjs');
  const code=await readFile(file,'utf8');
  const helper=await readFile(new URL('./circulation-navigation.mjs',import.meta.url),'utf8');
  const change=adapt(code);
  let exists=true;
  try{await access(dest);}catch(e){if(e.code!=='ENOENT')throw e;exists=false;}
  if(exists && await readFile(dest,'utf8')!==helper) throw Error('Different helper exists');
  if(change===code && exists) return console.log('Already installed');
  if(!flag) return console.log('Preview: install the completed-list predicate in src and update school-browser.mjs');
  await copyFile(file,backup,constants.COPYFILE_EXCL);
  if(!exists)await writeFile(dest,helper,{flag:'wx'});
  if(await readFile(file,'utf8')!==code)throw Error('Changed since preview');
  if(code!==change)await writeFile(file,change);
  console.log('Installed. Verify after restarting an idle browser service.');
}
if(process.argv[1] && resolve(process.argv[1])===fileURLToPath(import.meta.url))await main(process.argv.slice(2));
