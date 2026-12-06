# How to run MachineX 🚀

Follow these steps one by one. Don't skip any!
---

## What you need first

1. **Python** must be on your computer.
   - Not sure? Do step 2 below, then type `python --version` and press **Enter**.
   - If you see something like `Python 3.11.0`, you're good! ✅
   - If you see an error, ask a install Python from <https://www.python.org/downloads/>.
     When installing, tick the box that says **"Add Python to PATH"**.

2. **The project folder** (`Databases-Final-Project-Repository`) must be on your computer.

---

## Step 1: Open a terminal 🖥️

A terminal is a window where you type commands.

**Easiest way, with VS Code:**
1. Open the project folder in VS Code.
2. At the top, click **Terminal** → **New Terminal**.
3. A box opens at the bottom of the screen. That's your terminal!

---

## Step 2: Check the database exists 🗄️

The program needs a file called `machinex.db`. Look inside the folder `MachineX-schema`.

- **You see `machinex.db`?** Great, go to Step 3. ✅
- **You don't see it?** Type these two lines in the terminal, pressing **Enter** after each:

  ```
  cd MachineX-schema
  uv run python ingest.py
  ```

  ⏳ Wait. It downloads the data and can take a few minutes. When it's done, type this and press **Enter** to go back:

  ```
  cd ..
  ```

  (If it says `uv` is not found, ask a teammate. `uv` is a tool you only need for this one step.)

---

## Step 3: Start the program ▶️

Make sure you're in the main project folder, then type this and press **Enter**:

```
python UI/backend/app.py
```

You should see:

```
MachineX UI on http://127.0.0.1:8000
```

🎉 The program is running!

⚠️ **Don't close the terminal.** If you close it, the program stops.

---

## Step 4: Open it in your browser 🌐

1. Open your web browser (Chrome, Edge, Firefox…).
2. Type this in the address bar at the top and press **Enter**:

   ```
   http://127.0.0.1:8000
   ```

You don't need to start the frontend yourself. The command from Step 3 runs both the backend and the frontend.

---

## Step 5: Use it 🖱️

**✅ The daily check-in (left side of the first screen)**
This is the to-do list for the technicians. Every morning the computer checks all 100 machines and lists the ones that need a visit:
- 🔴 **Maintenance** = this machine will probably break very soon. Go first!
- 🟡 **Inspection** = something looks a bit strange. Go and have a look.

Each task tells you **which machine**, **which site**, **what is wrong**, **what to bring**, and **who should go** 👷.
When you have checked the machine, **tick the box** ☑️. Ticked tasks turn grey.
The data is from 2015, so use **◀ ▶** or the calendar to pick the day. It starts on **31 March 2015**.

**🗺️ The map (right side of the first screen)**
You see a map of Germany with the 5 factories. The coloured circle on a factory shows how many tasks are open there. Click a factory's white box, for example **Gütersloh**.

**🏭 The factory floor**
Each coloured square is one machine. Same colour = same kind of machine (the legend at the top tells you which). A red **!** or yellow **?** on a square means that machine is on today's check-in list. Click a square and a panel slides in with its tasks and **everything** about that machine. Click **✕ Close** (or press **Esc**) to close it.

**📋 The View button (top right)**
This shows all the machines as lists: click a site, then a machine, to see its details.

**🏠 Going back**
Click **🏠 Sites map** or **← All sites** to go back to the map. The browser's back button works too.

At the top, a green **"connected"** message means everything works. ✅

---

## Step 6: Stop the program ⏹️

Click inside the terminal and press **Ctrl + C** (hold `Ctrl`, then press `C`).

To start it again later, just do Step 3 again.

---

## Something went wrong? 🛠️

| What you see | What to do |
| --- | --- |
| `python is not recognized` | Python isn't installed, or "Add Python to PATH" wasn't ticked. Reinstall Python and tick that box. |
| `Database not found` | You skipped Step 2. Go back and do it. |
| `can't open file ... app.py` | You're in the wrong folder. Type `cd ..` and try again, or open the main project folder in VS Code. |
| An error that says `address` or `port`, or the page looks wrong | Maybe the program is already running in another terminal. Close the other terminals, or start on another number: `python UI/backend/app.py --port 8001`, then open `http://127.0.0.1:8001` |
| The browser says **"can't reach this page"** | The program isn't running. Go back to Step 3 and keep the terminal open. |
| A red **"backend not reachable"** message on the page | Same as above: start the program again (Step 3) and refresh the page (press **F5**). |
