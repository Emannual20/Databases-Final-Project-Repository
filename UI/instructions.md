# Beginner instructions

These steps help you start the MachineX web application if you have not used a command line before. The commands are in the [quick start](../MachineX-schema/README.md#quick-start), so there is only one version to keep up to date.

## 1. Open a terminal

1. Open the project folder in VS Code.
2. Choose **Terminal**, then **New Terminal**.

A panel opens at the bottom of the window. Type or paste commands there and press **Enter**.

## 2. Set up the project once

Follow steps 1, 3 and 4 of the [quick start](../MachineX-schema/README.md#quick-start). They download the data, create the databases and add a local administrator account. Step 2 opens the separate course interface, so you can skip it.

Run the commands in the order shown, and wait for each one to finish. The first download is about 80 MB.

## 3. Start the application

Run the command in step 5 of the quick start from the main project folder. Then open <http://127.0.0.1:8014/> in your browser.

Keep the terminal open. Closing it stops the application.

## 4. Look around

- Click a factory on the map to see its machines.
- Click a machine to see its readings, errors and maintenance.
- Move the pointer to the top or left edge of the screen to show the filters or menu.
- Choose 31 March 2015 as the report day to see the main example.

You can view everything without an account, except the daily check-in. The [user guide](../docs/USER-GUIDE.md) has a full tour.

## 5. Stop the application

Click inside the terminal and press **Ctrl+C**. To start again, repeat step 3.

## If something goes wrong

| Message or problem | What to do |
| --- | --- |
| `uv` is not recognised | Install uv as shown in the quick start, then open a new terminal |
| `Database not found` | Repeat step 2, and check that you are in the main project folder |
| `can't open file` | You are in the wrong folder. Open a new terminal from the main project folder |
| The port is already in use | Stop the other program, or use another port, such as `--port 8015` |
| The browser cannot reach the page | Check that the application is still running in the terminal |

More help is in the [troubleshooting section](../docs/USER-GUIDE.md#troubleshooting).
