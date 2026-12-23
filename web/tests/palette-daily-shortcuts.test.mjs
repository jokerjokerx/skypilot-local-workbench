import {test} from 'node:test';
import assert from 'node:assert/strict';
import {findPaletteTools as find} from '../task-palette.mjs';

test('cleanup and video aliases are exact navigation only; partial, negated and compound queries never execute',()=>{
  for(const [key,target,focus] of [['整理空白并去重','local-text','#local-text-mode'],['口播稿去重','local-text','#local-text-mode'],
    ['待办去重','local-text','#local-text-mode'],['视频信息','local-files','[data-video-inspect]'],['查看视频时长','local-files','[data-video-inspect]'],['视频尺寸','local-files','[data-video-inspect]']]){
    const {options,exact}=find(key);assert.equal(options.length,1,key);assert.equal(options[0],exact);
    assert.equal(exact.target,target);assert.equal(exact.focus,focus);assert.match(exact.hint,/手动/);
  }
  for (const key of ['整理空白','视频','查看视频'])assert.equal(find(key).exact,null);
  for (const key of ['自动播放视频','不要整理空白并去重','查看视频时长并保存','口播稿去重并下载','/home/me/movie.mp4'])
    assert.deepEqual(find(key),{options:[],exact:null});
});
