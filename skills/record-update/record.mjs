// Run against a trusted, offline demo. Never reuse a signed-in browser.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { chmodSync, linkSync, lstatSync, mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { chromium } from 'playwright';
import { join, resolve } from 'node:path';
import { setTimeout as wait } from 'node:timers/promises';

const viewport = {width:1440, height:726};
const time = ms => new Date(ms).toISOString().slice(11,23).replace('.',',');
// The recording overlay always follows the hotspot and ignores clicks.
// The browser performs every click and drag with its actual pointer.
function installPointer() {
  const el = document.createElement('span');
  el.setAttribute('aria-hidden', 'true');
  el.style.cssText = 'position:fixed;left:0;top:0;width:45px;height:45px;display:block;pointer-events:none;z-index:2147483647;filter:drop-shadow(0 2px 3px #0c0d2533)';
  function icon(d, hand) {
    const svg = `<svg width="45" height="45" viewBox="0 0 45 45" xmlns="http://www.w3.org/2000/svg" stroke-linejoin="round" stroke-linecap="round">
      <path d="${d}" fill="white" stroke="white" stroke-width="${hand ? 7.5 : 5}"/>
      <path d="${d}" fill="${hand ? '#fff' : '#141229'}" stroke="#100f27" stroke-width="${hand ? 2.8 : 1}"/>
    </svg>`;
    return 'url("data:image/svg+xml,' + encodeURIComponent(svg) + '")';
  }
  const arrow = icon('M6 8 Q5 5 8 6 L34 16 Q38 18 34 20 L23 23 Q22 23 22 24 L19 35 Q17.5 39 16 35 Z', false);
  const hand = icon('M13 19 L10.4 9.4 C9.2 4.5 15.9 3.1 17 8 L18 13.3 Q21.8 11.9 24 14.2 Q27.7 12.6 30.3 15 Q35.2 13.8 36.5 19 L38 26 Q39.5 34 31 36 L23 37.7 Q19 38.6 15 35.4 L8.8 29.2 Q6.8 27 9 23 Z M13 19 L14.5 25 M18 13.3 L19 19 M24 14.2 L25 18.8 M30.3 15 L31 19', true);
  const grab = icon('M9 20 L9 15 C8 10 14 9 15 13 C14 8 21 8 22 12 C22 8 28 9 29 13 C30 10 35 11 36 16 L37 24 Q38 31 32 35 L21 37 Q16 38 13 34 L7 27 C5 24 6 21 9 20 Z M9 20 L10 24 M15 13 L16 18 M22 12 L23 17 M29 13 L30 18',true);
  el.style.cssText+=';margin:0;padding:0;inset:0 auto auto 0;border:none;background-color:transparent;transition:none;will-change:transform';
  // Native dialogs and the moving row live in the top layer. Move only the recording cursor there.
  let x=0, y=0, pressed=false;
  const paint = () => {
    const drag = document.documentElement.hasAttribute('data-reordering');
    const hit = document.elementFromPoint(x,y);
    const over = (hit && getComputedStyle(hit).cursor === 'pointer') || hit?.closest('button:not(:disabled),a,[role="button"],[role="menuitem"],[data-reorder-handle],summary');
    const modal = document.querySelector('dialog[open]');
    const host = modal || document.body;
    if (el.parentElement !== host) host.append(el);
    if (drag && !el.matches(':popover-open')) {
      el.popover='manual';
      el.showPopover();
    } else if (!drag && el.hasAttribute('popover')) {
      if (el.matches(':popover-open')) el.hidePopover();
      el.removeAttribute('popover');
    }
    const dx = drag ? 16 : over ? 13 : 6, dy = drag ? 14 : 6;
    el.style.backgroundImage = drag ? grab : over ? hand : arrow;
    el.style.transformOrigin = dx+'px '+dy+'px';
    el.style.transform = 'translate3d('+(x-dx)+'px,'+(y-dy)+'px,0) scale('+(pressed && !drag ? .87 : 1)+')';
  };
  for(const name of ['pointermove','pointerdown','pointerup','dragenter','dragover','drop']) addEventListener(name,e=>{
    x=e.clientX; y=e.clientY;
    if (name==='pointerdown') pressed=true;
    if (name==='pointerup' || name==='drop') pressed=false;
    paint();
  },true);
  new MutationObserver(paint).observe(document.documentElement,{subtree:true,attributes:true,attributeFilter:['open','data-reordering']});
}

function actions(page) {
  let x=0,y=0;
  const move = async (tx,ty,duration=640,bend=15) => {
    const sx=x, sy=y, then=performance.now();
    let t=0;
    while (t<1) {
      t=Math.min(1,(performance.now()-then)/duration);
      const u=t*t*(3-2*t), z=Math.sin(u*Math.PI)*bend;
      x=sx+(tx-sx)*u+z*.35;
      y=sy+(ty-sy)*u-z;
      await page.mouse.move(x,y);
      if(t<1) await wait(14);
    }
  };
  const pos = async (node,fx=.5,fy=.5) => {
    await node.waitFor({state:'visible',timeout:6500});
    const box=await node.boundingBox();
    assert(box && box.width && box.height);
    const x=box.x+box.width*fx, y=box.y+box.height*fy;
    assert(x>0 && x<viewport.width && y>0 && y<viewport.height, 'control outside viewport '+String(node));
    return [x,y];
  };
  const click = async(node,ms=650,fx=.5,fy=.5) => {
    await move(...await pos(node,fx,fy),ms);
    await wait(160); await page.mouse.down(); await wait(90); await page.mouse.up(); await wait(270);
  };
  const insert = async(text,ms=85) => {
    for (const letter of text) { await page.keyboard.insertText(letter); await wait(ms); }
    await wait(380);
  };
  const startAt=async(tx,ty)=>{x=tx; y=ty; await page.mouse.move(x,y);};
  return {move,pos,click,insert,startAt};
}

function render(dir, files, cues, duration) {
  const run=(cmd,args)=>execFileSync(cmd,args,{cwd:dir,encoding:'utf8',timeout:240000});
  const save=(file,data)=>writeFileSync(join(dir,file),data);
  const lines=['ffconcat version 1.0'];
  for (const [i,{file,at}] of files.entries()) {
    const delta=(files[i+1]?.at??duration)-at;
    lines.push('file '+file,'option framerate 1000','duration '+Math.max(.001,delta/1000).toFixed(4));
  }
  lines.push('file '+files.at(-1).file,'option framerate 1000');
  save('frames.ffconcat',lines.join('\n')+'\n');
  for (const weight of ['Bold','Regular']) {
    const font=run('fc-match',['-f','%{file}','Noto Sans CJK SC:style='+weight]);
    symlinkSync(font,join(dir,weight+'.otf'));
  }
  const filters=['fps=30','format=yuv420p','pad=1440:810:0:0:0x171720'];
  const label=n=>String(n).padStart(2,'0');
  const srt=cues.map(({at,title,body},i)=>{
    const end=cues[i+1]?.at??duration;
    assert(end>at,'Subtitle timing must increase');
    const enable="enable='gte(t,"+at/1000+")*lt(t,"+end/1000+")'";
    const text=(value,font,size,x,color)=>{
      // Keep subtitle text out of FFmpeg's filter syntax, including %, quotes and colons.
      const file='cue-'+filters.length+'.txt';
      save(file,value);
      filters.push('drawtext=fontfile='+font+'.otf:fontsize='+size+':fontcolor='+color+':x='+x+':y=768-text_h/2:expansion=none:textfile='+file+':'+enable);
    };
    text(title,'Bold',23,40,'0xc1c9eb');
    text(body,'Regular',23,228,'0xf3f3f6');
    text(label(i+1)+' / '+label(cues.length),'Regular',15,'1400-text_w','0xb7b6c0');
    return [i+1,time(at)+' --> '+time(end),title+'　'+body+'\n'].join('\n');
  });
  save('clip.srt','\ufeff'+srt.join('\n'));
  for (const [file,vf,height] of [['clip.mp4',filters.join(','),810],['clip-clean.mp4','fps=30,format=yuv420p',726]]) {
    run('ffmpeg',['-nostdin','-loglevel','error','-filter_threads','1','-threads','1','-f','concat','-safe','0','-i','frames.ffconcat',
      '-an','-vf',vf,'-threads','1','-c:v','libx264','-crf','16','-preset','veryfast','-pix_fmt','yuv420p','-movflags','+faststart',file]);
    const [s]=JSON.parse(run('ffprobe',['-v','error','-show_entries','stream=codec_name,width,height,duration','-of','json',file])).streams;
    assert(s.codec_name==='h264' && s.width===viewport.width && s.height===height && Math.abs(s.duration-duration/1000)<.25,'Unexpected MP4 format or duration');
  }
}

export async function record({base,out,name,copy,prepare,colorScheme='dark'},scene) {
  assert(typeof name==='string' && /^[a-zA-Z0-9_-]{1,80}$/.test(name) && !name.endsWith('-clean'),
    'Choose a plain filename stem without a -clean suffix');
  assert(typeof copy==='string' && /^(Debug|Update|BigBang)｜[^\r\n]+\r?\n\r?\n\S/.test(copy),
    'Supply a report heading, blank line and description');
  const origin=new URL(base);
  const local=url=>url.host===origin.host && !url.username && !url.password;
  const demo=url=>local(url) && url.protocol==='http:' && /^\/demo(?:\/|$)/.test(url.pathname);
  assert(origin.protocol==='http:' && ['localhost','127.0.0.1'].includes(origin.hostname)
    && origin.port && !origin.username && !origin.password && origin.href===origin.origin+'/',
    'Use a local offline preview origin with an explicit port');
  mkdirSync(out,{recursive:true,mode:0o700});
  assert(!lstatSync(resolve(out)).isSymbolicLink(), 'Output directory cannot be a symbolic link');
  const dir=mkdtempSync(join(out,'.capture-'));
  const files=[], cues=[];
  try {
    // Routes alone do not intercept every redirect. Restrict Chromium itself to the preview host and port.
    const browser=await chromium.launch({args:[
      '--renderer-process-limit=2','--disable-dev-shm-usage','--disable-background-networking',
      '--proxy-server=http://127.0.0.1:0', '--proxy-bypass-list=<-loopback>;'+origin.host,
      '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1',
      '--force-webrtc-ip-handling-policy=disable_non_proxied_udp'
    ]});
    let duration;
    try {
      const context=await browser.newContext({viewport,locale:'zh-CN',colorScheme,timezoneId:'Asia/Shanghai',
        baseURL:origin.origin,serviceWorkers:'block',acceptDownloads:false});
      await context.route('**/*',async route=>{
        const request=route.request();
        const url=new URL(request.url());
        if (url.protocol!=='http:' || !local(url)) return route.abort();
        if (!request.isNavigationRequest()) return route.continue();
        if (!demo(url)) return route.abort();
        // An offline demo should render directly, never redirect through a sign-in page.
        const response=await route.fetch({maxRedirects:0}).catch(()=>null);
        if (!response || response.status()>=300 && response.status()<400) return route.abort();
        return route.fulfill({response});
      });
      await context.routeWebSocket('**/*',ws=>{
        const url=new URL(ws.url());
        if (url.protocol==='ws:' && local(url)) ws.connectToServer();
        else return ws.close();
      });
      const page=await context.newPage();
      page.setDefaultTimeout(30000);
      await prepare(page);
      assert(demo(new URL(page.url())), 'Open /demo on the preview origin before recording');
      await page.evaluate(()=>document.fonts.ready);
      await page.evaluate(installPointer);
      const pointer=actions(page);
      await pointer.startAt(380,190);
      const cdp=await context.newCDPSession(page);
      await cdp.send('Page.enable');
      let failure;
      const start=Date.now();
      cdp.on('Page.screencastFrame',({data,metadata,sessionId})=>{
        void cdp.send('Page.screencastFrameAck',{sessionId}).catch(()=>{});
        if (failure) return;
        const at=files.length ? (metadata.timestamp ? metadata.timestamp*1000 : Date.now())-start : 0;
        if (files.length && at<=files.at(-1).at) return;
        const file=files.length+'.jpg';
        try {
          writeFileSync(join(dir,file),Buffer.from(data,'base64'));
          files.push({file,at});
        } catch (err) { failure=err; }
      });
      await cdp.send('Page.startScreencast',{format:'jpeg',quality:96,maxWidth:viewport.width,maxHeight:viewport.height,everyNthFrame:1});
      const cue=(title,body)=>{
        assert([title,body].every(s=>typeof s==='string' && s.trim() && !/[\r\n]/.test(s)) && [...title].length<=7 && [...body].length<=39,'Use single-line captions up to 7 + 39 characters');
        cues.push({at:cues.length ? Date.now()-start : 0,title,body});
      };
      await scene({page,cdp,cue,wait,...pointer});
      assert(demo(new URL(page.url())), 'Stay on the isolated demo');
      duration=Date.now()-start;
      await cdp.send('Page.stopScreencast');
      if (failure) throw failure;
      assert(cues.length && files.length>=2 && files.at(-1).at<duration+500,'Missing captions or screencast frames');
    } finally {
      await browser.close();
    }
    assert(duration>=2000, 'Record at least two seconds');
    render(dir,files,cues,duration);
    writeFileSync(join(dir,'clip.txt'),copy.trim()+'\n');
    // Only completed recordings leave scratch space. Do not overwrite prior work.
    const published=[];
    try {
      for (const ext of ['.mp4','-clean.mp4','.srt','.txt']) {
        const source=join(dir,'clip'+ext), dest=join(out,name+ext);
        chmodSync(source,0o600);
        linkSync(source,dest);
        published.push(dest);
      }
    } catch (err) {
      for (const dest of published) rmSync(dest);
      throw err;
    }
  } finally {
    rmSync(dir,{recursive:true,force:true});
  }
}
