import test from 'node:test'
import assert from 'node:assert/strict'
import {parseFen,estimate,yuan,PER_FEN} from '../src/computeMoney.js'

test('enter yuan without a floating point cent conversion',()=>{
  for(const [v,c] of [['0.29',29],['0.35',35],['1.23',123],['0',0],['.5',50],['1000000.00',1e8]])
    assert.equal(parseFen(v),c)
  for(const v of [null,'','1.0001','-3','12345678','1e2','1,000','1000000.01'])assert.equal(parseFen(v),null)
  assert.equal(yuan(70*PER_FEN),'¥0.70')
  assert.equal(yuan(20,9),'¥0.00000002')
  assert.equal(yuan(20),'<¥0.0001')
  assert.equal(yuan(0),'¥0.00')
  assert.equal(yuan(null),'待核对')
})
test('cache is a subset of inputs and is never billed twice',()=>{
  const counts={input:393,read:256,output:11,write:0,long_write:0}
  const rate={input:'1',read:'0.02',output:'4',write:'1',long_write:'1'}
  assert.equal(estimate(rate,counts),186120)
  assert.equal(yuan(estimate(rate,counts),9),'¥0.00018612')
  assert.equal(estimate(rate,{...counts,read:0}),437000)
  assert.equal(estimate(rate,{...counts,read:500}),null)
  assert.equal(estimate(rate,{...counts,input:2.5}),null)
  assert.equal(estimate({...rate,read:'0.20118'},{...counts,input:1,read:1,output:0}),202)
})
