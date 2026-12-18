import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {spawnSync} from "node:child_process";
const files=["index.js","view/view.js","common/modules/motion.js","common/modules/utilities.js","common/modules/main.js","common/components/Panel.js","common/components/AppHeader.js"];
for(const file of files){const result=spawnSync(process.execPath,["--input-type=module","--check"],{input:readFileSync(file,"utf8"),encoding:"utf8"});assert.equal(result.status,0,file+": "+result.stderr);console.log("PASS syntax "+file);}
const sources=JSON.parse(readFileSync("common/assets/json/sources.json","utf8"));assert.equal(sources.featured.length,8);assert.equal(sources.other.length,21);
const original=spawnSync("git",["show","f464d2448895c7af5ecdaa29ea0859b627fe368c:common/assets/json/sources.json"],{encoding:"utf8"});if(original.status===0)assert.deepEqual(sources,JSON.parse(original.stdout));
assert.match(readFileSync("common/components/AppWeb.js","utf8"),/ADS_ENABLED = false/);console.log("PASS 29 sources and ads flag");
