import test from 'node:test';
import assert from 'node:assert/strict';
import { schedule, timeLabel, traceImpact, guestIndex } from './lib/operations.ts';

const dag = {
  nodes: ['a','b','c','d','e','f'].map(id => ({ id })),
  edges: [['a','b'], ['a','c'], ['b','d'], ['d','e'], ['c','e']],
};
test('breadth-first search chooses the shorter path and handles disconnected nodes', () => {
  const result = traceImpact(dag, 'a');
  assert.deepEqual(result.pathTo('e'), ['a','c','e']);
  assert.deepEqual(result.pathTo('f'), []);
  assert.deepEqual(result.visited, ['b','c','d','e']);
  assert.equal(result.distance.get('e'), 2);
});
test('reverse traversal returns ancestors and terminates on repeated links', () => {
  const reverse = traceImpact(dag, 'e', true);
  assert.deepEqual(reverse.pathTo('a'), ['e','c','a']);
  assert.equal(traceImpact(dag,'e').visited.length, 0);
  assert.deepEqual(traceImpact({ ...dag, edges: [...dag.edges, ['b','a']] }, 'a').visited, ['b','c','d','e']);
  assert.throws(() => traceImpact(dag, 'unknown'));
});
const stage = (id,start_time,duration_min,...depends_on) => ({id,start_time,duration_min,depends_on});
const wedding = [
  stage('arrival','15:10',50), stage('checkin','16:00',45,'arrival'),
  stage('baraat','17:00',45,'arrival','checkin'), stage('varmala','18:00',40,'baraat'),
  stage('dinner','19:00',90,'checkin','varmala'), stage('bidaai','21:00',45,'dinner'),
];
test('independent input order, free buffer and total float', () => {
  const plan = schedule([...wedding].reverse());
  assert.equal(plan.byId.get('arrival').free,0);
  assert.equal(plan.byId.get('arrival').slack,80);
  assert.equal(plan.byId.get('dinner').slack,30);
  assert.equal(plan.byId.get('bidaai').slack,0);
  assert.equal(timeLabel(plan.finish),'21:45');
  assert.equal(plan.changed.length,0);
});
test('a 40 minute dinner delay shifts departure by 10 minutes, including saved plans', () => {
  const plan = schedule(wedding, { id: 'dinner', minutes: 40 });
  assert.deepEqual(plan.changed.map(r => [r.id,r.shift]),[['dinner',40],['bidaai',10]]);
  assert.equal(plan.overrun,10);
  assert.equal(timeLabel(plan.projectedFinish),'21:55');
  const stored = schedule(wedding,{shifts:plan.changed.map(r=>({id:r.id,shift_min:r.shift}))});
  assert.equal(stored.projectedFinish,plan.projectedFinish);
  assert.equal(wedding[4].start_time,'19:00');
});
test('every stage absorbs exactly its available slack, including joins', () => {
  for (const row of schedule(wedding).rows) {
    for (let minutes=0; minutes<=180; minutes++) {
      const result = schedule(wedding, { id: row.id, minutes });
      assert.equal(result.overrun,Math.max(0,minutes-row.slack));
      for (const task of result.rows) for (const dep of task.depends_on) {
        const before=result.byId.get(dep);
        assert.ok(task.projected>=before.projected+before.duration_min);
      }
    }
  }
});
test('independent branches use the maximum predecessor finish without double counting', () => {
  const tasks = [stage('c','09:30',30,'a','b'),stage('b','09:00',30),stage('a','09:00',10),stage('d','10:00',30)];
  const plan=schedule(tasks,{id:'a',minutes:35});
  assert.equal(plan.byId.get('c').shift,15);
  assert.equal(plan.byId.get('a').slack,50);
  assert.equal(plan.overrun,0);
});
test('clock arithmetic preserves next-day labels on new and approved schedules', () => {
  const result=schedule(wedding,{id:'bidaai',minutes:180});
  assert.equal(timeLabel(result.projectedFinish),'00:45 +1d');
  const saved = schedule([stage('a','23:30',30),{...stage('b','00:10',30,'a'),day_offset:1}]);
  assert.equal(timeLabel(saved.finish),'00:40 +1d');
});
test('corrupt dependencies and invalid delays fail clearly', () => {
  assert.throws(()=>schedule([stage('a','13:00',15,'b'),stage('b','13:00',15,'a')]),/loop/);
  assert.throws(()=>schedule([stage('a','13:00',15,'b')]),/missing/);
  assert.throws(()=>schedule([wedding[0],wedding[0]]),/unique/);
  assert.throws(()=>schedule([stage('a','99:90',5)]),/start time/);
  assert.throws(()=>schedule(wedding,{id:'dinner',minutes:-5}),/minutes/);
  assert.throws(()=>schedule([stage('a','11:00',55),stage('b','11:30',30,'a')]),/overlap/);
});
test('prefix search supports partial names, ID, Unicode and guests with the same name', () => {
  const lookup=guestIndex([{id:'G001', name:'Kamla Devi (Dadi Maa)'},{id:'G003',name:'Dr. Meenakshi Iyer'},
    {id:'G004',name:'Kamla Devi (Dadi Maa)'},{id:'G006',name:'कमला देवी'}]);
  assert.deepEqual(lookup('DA ma').map(g=>g.id),['G001','G004']);
  assert.deepEqual(lookup('g003 mee').map(g=>g.id),['G003']);
  assert.deepEqual(lookup('देवी').map(g=>g.id),['G006']);
  assert.deepEqual(lookup('xyz'),[]);
  assert.deepEqual(lookup(' '),[]);
});
