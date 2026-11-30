# Story

Owner: Person 8 (Product Owner and story). Full case: [case-brief.md](case-brief.md).

## The person

**Stefan Wagner** is one of two maintenance technicians covering Plant 2 of RICE & SHINE in Warendorf, where gearbox housings are machined in three shifts. His route also takes him to Beckum. He checks machines by the calendar, so he spends his mornings inspecting healthy machines.

## The problem

Warendorf supplies gearboxes and seed-metering parts to Ahlen, Beckum and Soest. When a machining centre in Warendorf stops without warning, three other plants run short. The warning signs are there in the machine data, but nobody looks at them.

## The decision MachineX changes

Which machine Stefan visits first this morning, and which warning can wait.

## The first query

"Which machines had the most errors and the biggest vibration rise above their own 7-day baseline in the last 24 hours, and have no open work order?" (Q1 in [`queries.sql`](../queries.sql))

## The moment we demo

Tuesday 31 March 2015, 06:00. Q1 ranks **Machining Centre 3 in Warendorf** first of all 100 machines: 3 errors in 24 hours, vibration 31.9% above its own baseline. At 06:00 the next morning two of its components fail. With MachineX, Stefan would have been there a day early.

## The 60-second pitch

"This is Stefan. He looks after the machines in RICE & SHINE's Warendorf plant, and when a machine there stops, three other plants run short of gearboxes. Today he walks a fixed route and checks machines that are fine. MachineX reads every machine's hourly sensor data and ranks them by how far each one drifts from its own normal. Here is Tuesday morning: Machining Centre 3 is at the top, with three errors and vibration up by a third. The next morning it failed. Let us show you how the data gets there, and how the database keeps it honest."

## Why it matters to us

_Each of us fills in one sentence, in our own words, before the fair. A shop-floor job or internship makes the strongest version._

- _(name)_: _(why this matters to me)_
- _(name)_: _(why this matters to me)_
