# MachineX: Databases Final Project

**Group project for the Databases course at HSBI, by nine students.**

MachineX helps a maintenance team decide which machine to visit first. It uses an SQLite database, ten SQL queries and two browser interfaces. The case is RICE & SHINE, a fictional manufacturer of agricultural machinery with five plants and 100 machines.

**[Open the live demonstration](https://buddybikes-hsbi.swedencentral.cloudapp.azure.com/machinex/)** (read-only for visitors) · **[Watch our presentation](https://drive.google.com/drive/folders/10OygVu3Mp85VrfZQCIxliLivmEmFsMXS)** · **[Install and run it](MachineX-schema/README.md#quick-start)**

![MachineX home page with a map of the five plants](docs/images/machinex-factory-map.png)

## Project documentation

| Topic | Document |
| --- | --- |
| Project overview and objectives | [Overview](docs/Overview.md) |
| System architecture and database design | [Architecture](docs/ARCHITECTURE.md) |
| How to install and run the project | [Quick start](MachineX-schema/README.md#quick-start) |
| Front-end and back-end technologies | [Technology](MachineX-schema/README.md#technology) |
| Current implementation status | [Status](docs/STATUS.md#current-implementation) |
| Outstanding features and milestones | [Milestones](docs/STATUS.md#milestones), [outstanding work](docs/STATUS.md#outstanding-work) |
| Architectural and technical decisions | [Decisions](docs/DECISIONS.md) |
| Where and how AI tools were used | [AI log](MachineX-schema/docs/ai-log.md) |

**More documents:** [features](docs/FEATURES.md) · [learning goals](docs/LEARNING-GOALS.md) · [contributions](docs/CONTRIBUTIONS.md) · [user guide](docs/USER-GUIDE.md) · [testing](docs/TESTING.md) · [evaluation](MachineX-schema/docs/benchmarks/evaluation.md) · [interface documentation](MachineX-schema/docs/interface/README.md)

## What we did

**The problem.** RICE & SHINE checks its machines on fixed dates. Technicians spend time on healthy machines, while a machine that is slowly wearing out goes unnoticed until it stops.

**Our approach.** We compare each machine with its own recent behaviour.

1. We designed a database for the plants, machines, sensor readings, failures and maintenance work.
2. We loaded a public dataset with 876,100 hourly sensor readings from 2015.
3. We wrote ten SQL queries for everyday maintenance questions.
4. We added database rules that open alerts and refuse illegal work-order changes.
5. We built browser interfaces, so the data can be used without writing SQL.
6. We tested the result and measured its speed.

**The result.** For 31 March 2015 at 06:00, MachineX ranks Machining Centre 3 in Gütersloh first of all 100 machines. Two of its components fail the next morning.

**How we worked.** We divided the project into nine work packages in three groups: data, proof and interface. We planned with a Trello board and SCRUM meetings, worked on separate branches and combined them through pull requests. The hardest part was combining features that worked alone but affected each other, such as the two alert systems. The [feature report](docs/FEATURES.md#problems-and-solutions) explains how we solved this.

## Results

| Area | Result |
| --- | --- |
| Database | 17 tables. Loading the data again adds no duplicates |
| Speed | An index reduced the main query from 101.8 ms to 2.1 ms |
| Tests | 154 database, 291 application and 22 browser tests ([details](docs/TESTING.md)) |
| Security | Bound parameters, read-only public access and separate user roles |

## Team

| Member | Main area | GitHub | Portfolio | Report |
| --- | --- | --- | --- | --- |
| Sanjay Pachan Maheshwari | Schema, ingestion, integration | [yajnas-crypto](https://github.com/yajnas-crypto) | [Portfolio](https://github.com/yajnas-crypto/databases_portfolio_sanjay) | [Contributions](docs/CONTRIBUTIONS.md#sanjay-pachan-maheshwari) |
| Sebastian Soon | Original interface, process, documentation | [Emannual20](https://github.com/Emannual20) | [Portfolio](https://github.com/Emannual20/databases-portfolio) | [Contributions](docs/CONTRIBUTIONS.md#sebastian-soon) |
| Myo Min Lin | Ingestion, data verification | [mmlin801597](https://github.com/mmlin801597) | [Portfolio](https://github.com/mmlin801597/databases-portfolio) | [Contributions](docs/CONTRIBUTIONS.md#myo-min-lin) |
| Htet Naing | Data contract, fixtures, meeting records | [htetnaing28](https://github.com/htetnaing28) | [Portfolio](https://github.com/htetnaing28/database-htetportfolilo) | [Contributions](docs/CONTRIBUTIONS.md#htet-naing) |
| Jonathan Behring | Queries, performance | [Jonathan-T-B](https://github.com/Jonathan-T-B) | [Portfolio](https://github.com/Jonathan-T-B/databasesclass) | [Contributions](docs/CONTRIBUTIONS.md#jonathan-behring) |
| Aron Grudaj | Alert rules, database triggers | [AronGrudaj](https://github.com/AronGrudaj) | [Portfolio](https://github.com/AronGrudaj/Databases-Portfolio) | [Contributions](docs/CONTRIBUTIONS.md#aron-grudaj) |
| Jomarie Chris Manuel | Security, evaluation | [jmanuel08](https://github.com/jmanuel08) | [Portfolio](https://github.com/jmanuel08/database-jomportfolio) | [Contributions](docs/CONTRIBUTIONS.md#jomarie-chris-manuel) |
| Isa Babayev | Interface, extended application | [isa-babayev-ibabayev](https://github.com/isa-babayev-ibabayev) | [Portfolio](https://github.com/isa-babayev-ibabayev/databases-portfolio) | [Contributions](docs/CONTRIBUTIONS.md#isa-babayev) |
| Slassi Rayan | Story, requirements, predictive maintenance | [rayansls](https://github.com/rayansls) | [Portfolio](https://github.com/rayansls/Databases) | [Contributions](docs/CONTRIBUTIONS.md#slassi-rayan) |

The [team page](MachineX-schema/docs/team.md) lists the assigned roles, and the [SCRUM notes](MachineX-schema/docs/SCRUM/README.md) record our meetings.

## Repository structure

| Folder | Contents |
| --- | --- |
| [`MachineX-schema/`](MachineX-schema/README.md) | Database, data loading, queries, course interface and project documents |
| [`UI/`](UI/README.md) | Web application |
| [`docs/`](docs/README.md) | Overview, reports and guides |
| [`tools/`](tools/README.md) | Demonstration data, browser tests and measurement scripts |

## Data and licences

The data comes from the public Microsoft Azure *Predictive Maintenance* dataset. It is simulated teaching data, not data from a real factory. Machine states and OEE figures are generated by our own scenarios and marked *Sim* in the application. Licences for the JavaScript libraries are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
