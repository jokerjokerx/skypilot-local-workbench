// Public display-only metadata. The browser never sends directly to any returned URL.
export const DEFAULT_PROTOCOL='chat-completions';
const tails=new Map([['chat-completions','/chat/completions'],['responses','/responses']]);
export const protocolLabel=p=>p==='chat-completions'?'Chat Completions':p==='responses'?'Responses':'';
export const publicModel=s=>typeof s==='string'&&/^[a-z\d][a-z\d.:/_-]{0,159}$/i.test(s)&&!s.includes('..')&&!/^(sk-|ghp_)/i.test(s);
const invalid=()=>{throw Error('invalid public provider metadata');};
const local=h=>{h=h.toLowerCase().replace(/\.+$/,'');return h==='localhost'||h.endsWith('.localhost')||h==='[::1]'||/^127\./.test(h);};
export function proposedRoutes(raw,protocol=DEFAULT_PROTOCOL){
  if(!tails.has(protocol)||typeof raw!=='string'||raw.length>1024||!/^https:\/\//i.test(raw)||/[\s\u0000-\u001f\u007f\\?#@%]/u.test(raw)||
      /(?:sk-|ghp_)[a-z\d_-]{8,}/i.test(raw)||/(?:^|\/)\.{1,2}(?:\/|$)/.test(raw))return null;
  let u;try{u=new URL(raw);}catch{return null;}
  if(u.protocol!=='https:'||!u.hostname||local(u.hostname)||u.username||u.password)return null;
  const prefix=u.pathname.replace(/\/+$/,'')||'/v1';
  if(!/^\/(?:[a-z\d_~.-]+(?:\/[a-z\d_~.-]+)*)$/i.test(prefix)||/\/(?:chat\/completions|responses|audio\/transcriptions)$/i.test(prefix))return null;
  const baseUrl=u.origin+prefix, inferenceUrl=baseUrl+tails.get(protocol), audioUrl=baseUrl+'/audio/transcriptions';
  return Object.freeze({baseUrl,inferenceUrl,audioUrl,host:u.host,protocol});
}
export function publicRoute(status){
  if(!status||!['mock','none','remote'].includes(status.provider))invalid();
  if(status.provider!=='remote'){
    for(const name of ['protocol','inferenceUrl','audioUrl','destination'])if(status[name]!==undefined&&status[name]!=='')invalid();
    return Object.freeze({protocol:'',inferenceUrl:'',audioUrl:''});
  }
  const {protocol,inferenceUrl,audioUrl,destination}=status;
  if(!tails.has(protocol)||typeof inferenceUrl!=='string'||!inferenceUrl.endsWith(tails.get(protocol))||!publicModel(status.model))invalid();
  const routes=proposedRoutes(inferenceUrl.slice(0,-tails.get(protocol).length),protocol);
  if(!routes||routes.inferenceUrl!==inferenceUrl||routes.host!==destination)invalid();
  if(status.audioSupported===true){if(audioUrl!==routes.audioUrl||!publicModel(status.audioModel))invalid();}
  else if(audioUrl!==''||(status.audioSupported!==false&&status.audioSupported!==undefined)||
      (status.audioModel!==''&&status.audioModel!==undefined))invalid();
  return Object.freeze({protocol,inferenceUrl,audioUrl});
}
export const sameRoute=(a,b)=>!!a&&!!b&&a.protocol===b.protocol&&a.inferenceUrl===b.inferenceUrl&&a.audioUrl===b.audioUrl;
export const inferenceLabel=m=>protocolLabel(m.protocol)+' · '+m.inferenceUrl+' · 模型 '+m.model;
