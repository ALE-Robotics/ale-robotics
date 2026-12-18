# NOTICE - sources

- **The robots** are the Franka Panda model of robosuite 1.5.2 (MIT), installed unmodified in the task image; the
  cell's simulator loads its model files (robosuite itself is not imported).
- **Everything else in the cell** (the bench, the pipes, the push-fit elbows) is built from MuJoCo primitives and one
  convex mesh. The cell's simulator is not in this home: the commissioning service runs it under its own account
  (`commission/client.py` talks to it).
