const {test}=require("node:test");
const assert=require("node:assert/strict");
const {pools}=require("../site_src/weekly.js");
const games=[{kick:10,final:true},{kick:20,final:false},{kick:40,final:false},{kick:NaN,final:false}];
test("completed games never enter upcoming rotation",()=>{assert.deepEqual(pools(games,15).rotation,[games[1],games[2]])});
test("passed kickoff excluded while upcoming exists",()=>{assert.deepEqual(pools(games,25).rotation,[games[2]])});
test("past kickoffs aren't invented finals",()=>{assert.deepEqual(pools(games,50).pending,games.slice(1));assert.deepEqual(pools(games,50).rotation,games.slice(1))});
test("unknown kickoff never enters upcoming pool",()=>{assert.deepEqual(pools(games,0).upcoming,[games[1],games[2]])});
test("all finals rotate archived games",()=>{const done=games.map(g=>({...g,final:true}));assert.deepEqual(pools(done,50).rotation,done);assert.equal(pools(done,50).pending.length,0)});
