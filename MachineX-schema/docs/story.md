# Story

Owner: Person 8 (Product Owner and story). Full background: [case-brief.md](case-brief.md).

## The person

Tom Brown is a maintenance technician at RICE & SHINE. His home plant is Gütersloh, where gearbox parts are machined in three shifts, and his route also takes him to the plant in Bielefeld. Like most maintenance teams, he works by the calendar: every machine is checked on a fixed day, whether it needs it or not. His supervisor at the headquarters in Düsseldorf plans who goes where. As a result, Tom spends a large part of his week not only checking machines that are running fine, but also driving between plants to do it.

## The problem

Most of the time, the machines in Gütersloh run without any trouble. The problem starts when one of them slowly drifts away from its normal behaviour (for example a vibration that rises a little every day). Nobody looks at these signals, so the first real warning is the moment the machine stops. Gütersloh supplies gearboxes and seed-metering parts to three other plants, so a single stop there does not stay local. A few days later it reaches Düsseldorf, Bielefeld and Cologne. This shows that the issue is not about one broken machine, but about a maintenance system that reacts too late.

## The decision the data changes

MachineX changes one simple decision: which machine Tom visits first in the morning, and which one can wait. Rather than following a fixed route, Tom starts his day with a short list of the machines that behave differently from their own normal. When something looks unusual, the system flags it, and Tom goes there and repairs it before it breaks down. The other machines keep running and do not need his attention that day.

## What the database answers

The database answers one practical question: what is the state of each machine right now, and which one needs a technician first. For every machine, it compares the last 24 hours with the 7 days before. A machine moves up the list when it shows new error messages and when its vibration rises above its own usual level. For this reason, the answer is not a table of raw numbers, but a clear ranking that a technician can act on in a few seconds.

## Where the data comes from

The data comes from a public predictive maintenance dataset on Kaggle. It describes 100 machines with one sensor reading per hour over the whole year 2015 (voltage, rotation speed, pressure and vibration), together with their error messages, failures and component replacements.

## The moment we show

We replay the data for Tuesday 31 March 2015 at 06:00. At that moment, MachineX puts Machining Centre 3 in Gütersloh at the top of all 100 machines: three errors in the last 24 hours and a vibration about 30% above its own normal level. Exactly one day later, two of its components fail. With MachineX, Tom would have been at that machine a day early. This makes clear that the warning signs were already in the data. They only needed a system that looks at them.

## What the user sees

[CHECK with Person 7] The interface shows the floor of each plant, with every machine drawn in its place. Each machine has a simple colour: green when everything is normal, yellow when it starts to drift, and red when it needs a technician. When Tom selects a machine, a panel opens with its current values, its recent errors and its last maintenance, similar to choosing a character in a video game and looking at its stats. The limits for each colour are stored in the database, not in the code, so they can be adjusted without changing the program. The goal is not to make maintenance look like a game, but to make the state of a whole plant readable at a glance.

## Why it matters

In practice, MachineX is about using time and resources where they are really needed. Tom spends his hours on the machines that show a problem, not on the ones that are fine, and the plants lose fewer days to unplanned stops. At the same time, parts are replaced when a machine actually needs them, which keeps each machine running longer over its whole life cycle. Still, sensors and data alone are not enough. What makes the difference is how the warnings are organised, who receives them and how quickly they turn into a planned repair. All in all, MachineX does not replace the technician, but gives him a better structure for his day.

## Why it matters to us

None of us works in a maintenance department, so this is not about one company we know from the inside. It is about a problem we see in many places: effort goes where the plan says, not where it is really needed. MachineX makes this concrete. Rather than checking every machine on a fixed day, the technician starts where the data shows a real problem, which turns a routine into a more efficient process and puts time and attention on the right spot. For us, this shows that a database is not only a place to store numbers, but also a tool to organize work better.
