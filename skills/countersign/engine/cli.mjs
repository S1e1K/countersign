import {readFileSync} from 'node:fs';
import {createInterface} from 'node:readline';
import {Worker} from 'node:worker_threads';
import {fileURLToPath} from 'node:url';
import {isDeepStrictEqual} from 'node:util';
const src=readFileSync(new URL('./engine.js',import.meta.url),'utf8');
export function run(input){
 return new Promise((resolve,reject)=>{
 const w=new Worker('const {parentPort}=require("node:worker_threads");\n'+src+'\nparentPort.on("message",x=>parentPort.postMessage(evaluate(x)))',{eval:true,resourceLimits:{maxOldGenerationSizeMb:96}})
 const t=setTimeout(()=>{w.terminate();reject(Error('Timeout'))},6000)
 const done=()=>{clearTimeout(t);w.terminate()}
 w.once('message',v=>{done();resolve(v)});w.once('error',e=>{done();reject(e)});w.postMessage(input)
 })
}
// 退出码：0 可以继续，1 没能判断，2 还没完成，3 判断了但不能继续。标准输出的内容不受影响。
const CODE={pass:0,advisory:0,invalid:1,unrecognised:1,pending:2,refused:3}
// 只做分析、不下结论的模式。以后新增这类模式，须在回复里写 "advisory":true；
// 新增会下结论的模式，须用 verdict（pass、fail 或 unknown）或布尔值 pass、accepted、passed 写结论。
// 两样都没有，或写了别的值，都按没能判断处理，不会悄悄返回 0。
const ADVISORY=new Set(['replay','diverge','isolate','weigh','inject','calibrate','contrast','admit','compare','omit'])
const VERDICT={verdict:['pass','fail','unknown'],pass:[true,false],accepted:[true,false],passed:[true,false]}
export function conclude(r){
 if(r?.ok!==true)return 'invalid'
 if(Array.isArray(r.answers)&&Array.isArray(r.receipts)){
  if([r.answers,r.trial,r.whyNot,r.contrast,r.access].flat().some(x=>x?.error))return 'invalid'
  const held=a=>('status' in a&&a.status!=='usable')||(a.resolution!==undefined&&a.resolution?.status!=='unique')
  return r.receipts.some(x=>x.status!=='applied'&&x.status!=='duplicate')||r.answers.some(held)?'refused':'pass'
 }
 if(r.mode==='advance'){
  if(r.status==='blocked'||r.receipts.some(x=>x.status==='failed'))return 'refused'
  return r.status==='complete'?'pass':r.status==='active'?'pending':'unrecognised'
 }
 const said=Object.keys(VERDICT).filter(k=>k in r)
 if(said.some(k=>!VERDICT[k].includes(r[k])))return 'unrecognised'
 if(said.length)return said.every(k=>r[k]===VERDICT[k][0])?'pass':'refused'
 return r.advisory===true||ADVISORY.has(r.mode)?'advisory':'unrecognised'
}
export const exitCode=r=>CODE[conclude(r)]
const MUTE='回复里没有认得出的结论，也没有写 "advisory":true：'
if(process.argv[1]===fileURLToPath(import.meta.url)){
 if(process.argv[2]==='--test'){
 try{
  const cases=JSON.parse(readFileSync(new URL('./cases.json',import.meta.url),'utf8'))
  for(const c of cases){
   if(!isDeepStrictEqual(await run(c.input),c.expected))throw Error('Failed '+c.id)
   if(conclude(c.expected)==='unrecognised')throw Error(MUTE+c.id)
  }
  console.log('PASS',cases.length)
 }catch(e){console.error(e.message);process.exitCode=1}
 }else{
 // 多行时取最严重的一个：1 重于 3，3 重于 2，2 重于 0。
 const weight=[0,3,1,2];let worst=-1
 const note=c=>{if(worst<0||weight[c]>weight[worst])worst=c}
 for await(const raw of createInterface({input:process.stdin})){
 const line=raw.trim()
 if(!line)continue
 try{
  const reply=await run(JSON.parse(line));console.log(JSON.stringify(reply));note(exitCode(reply))
  if(conclude(reply)==='unrecognised')console.error(MUTE+'按没能判断处理')
 }catch(e){console.error(e.message);note(1)}
 }
 if(worst<0){console.error('没有收到输入。');worst=1}
 process.exitCode=worst
 }
}
