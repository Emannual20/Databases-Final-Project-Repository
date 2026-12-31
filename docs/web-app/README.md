# Web application documentation

How the MachineX web application works and how it was developed. To install and run it, use the [quick start](../../MachineX-schema/README.md#quick-start). The code is in [`UI/`](../../UI/README.md).

| Document | Contents |
| --- | --- |
| [Development](development.md) | What was built, problems, solutions and limitations |
| [Security](security.md) | Roles, sign-in and protection of changes |
| [Sensor limits](thresholds.md) | When a sensor value counts as a problem |
| [Database and alerts](../DATABASE-AND-ALERTS.md) | Migrations and the two alert systems |
| [Methodology](methodology.md) | Definitions and formulas |
| [Performance](performance.md) | Measured response times |
| [API](api.md) | All HTTP routes |
| [Database diagram](schema-er.md) | Tables of the application database |

## Screenshots

Unedited screenshots are in [`evidence/`](evidence):

| Folder | Shows |
| --- | --- |
| [`machinex-app/`](evidence/machinex-app) | Queries, input errors, work orders and factory floor |
| [`fresh-clone/`](evidence/fresh-clone) | The project running from a new clone |
| [`azure/`](evidence/azure) | The live demonstration, including phone width |
| [`github/`](evidence/github) | Branch and commits |

The [factory check](evidence/factory-machine-verification.txt) compares all 100 machines in the 2D and 3D views with the database.
