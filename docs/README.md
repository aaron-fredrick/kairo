# Kairo documentation

| Read this | To find out |
| --- | --- |
| [Plan](plan/README.md) | What we are building, in which order, and what is done |
| [Architecture](architecture/README.md) | The applications, what each is responsible for, and the rules between them |
| [Event protocol](architecture/protocol.md) | What clients and servers say to each other live, and how no message gets lost |
| [Telemetry](architecture/telemetry.md) | Logs, traces and metrics: one format for all services |
| [Testing](testing.md) | The levels of tests, what runs when, and how to run them |
| [Interface design](design/README.md) | How the web app looks and behaves, and why |
| [Decisions](architecture/decisions.md) | Why it is built this way, and what is still open |

## Diagrams

The diagrams follow the [C4 model](https://c4model.com): each level zooms in on the one before.

| Level | Diagram | Shows |
| --- | --- | --- |
| 1 | [Context](architecture/c4/1-context.md) | Who uses Kairo and what it depends on |
| 2 | [Containers](architecture/c4/2-containers.md) | The applications and data stores, now and as planned |
| 3 | [Core components](architecture/c4/3-components-core.md) | The modules inside core |
| 3 | [Gateway components](architecture/c4/3-components-gateway.md) | The parts inside the gateway |
| - | [Dynamic](architecture/c4/dynamic.md) | How sign-in, messages, files and voice work step by step |
| - | [Deployment](architecture/c4/deployment.md) | The ways to host it, from one computer to a cluster |

There is no level 4 (code) diagram: the code itself is the accurate version.

**Keep these current.** A change that adds an application, a module, a dependency between
modules or a hosting setup updates its diagram in the same pull request.
