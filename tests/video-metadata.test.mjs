import { test } from 'node:test';
import assert from 'node:assert/strict';
import { videoContainer, indexFiles, filterFiles, LIMITS } from '../web/local-files.mjs';
const ftyp=(brand='isom')=>Buffer.concat([Buffer.from([0,0,0,24]),Buffer.from('ftyp'+brand,'ascii'),Buffer.alloc(4),Buffer.from('iso2mp41','ascii')]);
const ebml=(type='webm')=>Buffer.concat([Buffer.from('1a45dfa387428284','hex'),Buffer.from(type,'ascii'),Buffer.from('18538067','hex')]);
test('admit recognizable compatible container heads only; no full-file integrity claim',()=>{
  assert.equal(videoContainer(ftyp(),'mp4'),'video/mp4');
  assert.equal(videoContainer(ebml(),'webm'),'video/webm');
  assert.equal(videoContainer(ftyp('qt  '),'mp4'),'');
  assert.equal(videoContainer(ftyp(),'webm'),'');
  assert.equal(videoContainer(ebml(),'mp4'),'');
  assert.equal(videoContainer(ftyp().subarray(0,17),'mp4'),'');
  assert.equal(videoContainer(ebml('junk'),'webm'),'');
  const tiny=ebml();tiny[4]=0xff;assert.equal(videoContainer(tiny,'webm'),'');
  const noseg=ebml();noseg[12]=255;assert.equal(videoContainer(noseg,'webm'),'');
  for(const invalid of [null,new Uint8Array(4097),Buffer.from('<svg/>'),Buffer.alloc(31),Buffer.from('1a45dfa3994282847765626d','hex')]) {
    for(const ext of ['mp4','webm'])assert.equal(videoContainer(invalid,ext),'');
  }
});
test('metadata catalog by filename only, preserves unknown types; 32 MiB admission limit',()=>{
  const files=['clip.MP4','capture.WEBM','source.mov','unknown'].map(name=>({name,size:17,lastModified:0,get type(){throw Error('not read');},get arrayBuffer(){throw Error('not read');}}));
  const {records}=indexFiles(files,false);
  assert.deepEqual(filterFiles(records,{kind:'video'}).map(x=>x.path),['capture.WEBM','clip.MP4']);
  assert.equal(filterFiles(records,{kind:'other'}).length,2);assert.equal(LIMITS.video,32*1024**2);
});
