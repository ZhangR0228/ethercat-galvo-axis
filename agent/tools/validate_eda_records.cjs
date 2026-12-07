const fs = require('fs');
const path = require('path');
const validator = require('./vendor/easyeda-format-skill-main/validate.js');
const records = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const failures = [];
for (const {docType, header, value} of records) {
  const outer = validator.validateOuter(header);
  const inner = validator.validateFormat(header.type, value, docType);
  if (!outer.valid || !inner.valid) failures.push({docType,type:header.type,id:header.id,errors:[...outer.errors,...inner.errors]});
}
const unique = new Map();
for (const f of failures) for (const e of f.errors) unique.set([f.docType,f.type,e.field,e.message].join('|'), {docType:f.docType,type:f.type,...e});
console.log(JSON.stringify({valid:failures.length===0, checked:records.length, failedRecords:failures.length, issues:[...unique.values()]},null,2));
process.exit(failures.length ? 1 : 0);
