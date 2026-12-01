# Vintage Story Minesweeper Solver

**Version:** 4.1 | **Game mod:** Advanced Research 2.0.0 | **Platform:** Windows

Automatically solves the research Minesweeper minigame using screenshots, mathematical constraints and optional probability-based guesses. It can continue an existing game and does not access game memory.

## Compatibility

This script only works with the Minesweeper minigame in the Vintage Story mod **Advanced Research 2.0.0** on Windows. It does not work with Windows Minesweeper, the Microsoft Store version, browser Minesweeper, or any other mod or skin.

The solving math is ordinary Minesweeper logic, but the script never reads game memory. It screenshots the board, classifies each tile by color, and left-clicks. The tile colors, the dark `RGB(46, 46, 46)` board frame, and the four board sizes below are taken from that mod. Pointing at the corner tiles is not enough: another Minesweeper fails during frame detection or on the first tile it cannot recognize.

## 1. First-time setup

1. Install Python 3 if it is not already installed.
2. Put `script.py` in a folder (for example, `Desktop\python minesweeper script`). If downloaded as a ZIP, extract it first.
3. Open that folder in VS Code and open its terminal (**Terminal > New Terminal**).
4. Install the dependencies once:

   ```powershell
   python -m pip install pyautogui pillow numpy scipy
   ```

5. Test the installation:

   ```powershell
   python -u script.py --self-test
   ```

   Expected result:

   ```text
   PASS: dependencies loaded; safe solver and exact probability tests work.
   ```

## 2. Run the solver

Open the Minesweeper minigame in Vintage Story. The entire board must be visible on your primary monitor, and at least one square must already be revealed. You can use a game already in progress.

In the VS Code terminal, run:

```powershell
python -u script.py
```

For a standard Expert game with automatic guessing, enter:

```text
Difficulty [expert/medium/easy/hard] (expert): expert
TOTAL mines, including flags [99]: 99
Guess mode [assisted/automatic/safe] (assisted): automatic
```

Pressing Enter accepts the default shown in parentheses or brackets.

### Difficulty settings

| Difficulty | Board (columns x rows) | Default total mines |
| --- | --- | ---: |
| Easy | 9 x 9 | 10 |
| Medium | 16 x 16 | 40 |
| Hard | 24 x 16 | 70 |
| Expert | 30 x 16 | 99 |

**Enter the total number of mines, including any existing flags, not the remaining mine counter.** For example, if Expert shows 96 mines remaining and you have placed 3 flags, enter 99. If your server uses a different total, enter that total instead.

### Guess modes

| Mode | Behaviour |
| --- | --- |
| `safe` | Opens only mathematically proven safe squares; stops when a guess is needed. |
| `assisted` (default) | Proposes the lowest-risk guess, displays its risk in the terminal and waits for F7 approval. |
| `automatic` | Makes the lowest-risk guess without asking and continues solving. |

## 3. Calibrate and start

1. Switch to Vintage Story when the terminal asks you to calibrate.
2. Hover over the **centre of the top-left tile** and press **F8**.
3. Hover over the **centre of the bottom-right tile** and press **F8** again.
4. The script automatically aligns to the board frame and opens `minesweeper_preview.png`.
5. Inspect the preview before allowing any clicks:
   - Green (+): mathematically safe tile.
   - Red (X): proven mine; the script leaves it closed.
   - Small numbers: recognized clues, including zero for blank open tiles.
   - F: existing player flag.
6. If the grid and recognized clues match the actual game, close the preview, return to Vintage Story and press **F8** to start.
7. Keep the game focused and the board stationary. Do not move the mouse or click tiles while the solver is running.

The script opens squares with left-clicks only. It does not place flags automatically or click revealed numbers. Flags are not assumed to be correct by the mathematical solver.

## 4. Controls

| Key / action | Function |
| --- | --- |
| F7 | Approve one proposed risky click in assisted mode. |
| F8 | Select calibration points, approve preview, pause or resume. |
| F9 | Emergency stop. |
| Move mouse to the top-left screen corner | PyAutoGUI fail-safe. |

In assisted mode, the cursor moves to the proposed tile and the terminal reports the mine probability. Keep Vintage Story focused; switching windows can stop the solver. Press F7 only if you accept the risk, or F9 to stop.

## 5. Troubleshooting

| Message / problem | What to do |
| --- | --- |
| Script exits immediately | Save `script.py` (Ctrl+S), run `python -u script.py --self-test`, and check that the full file is present. |
| `ModuleNotFoundError` | Run the dependency installation command using the same `python` command used to launch the script. |
| `Grid geometry is not plausible` / frame detection fails | Restart the script, verify difficulty, and select the exact centres of the two corner tiles. Keep the whole board visible. |
| `Unrecognized tile; refusing to click` | Restart and recalibrate; if it repeats, inspect or share the diagnostic images. |
| `Clues are inconsistent` | Check the total mine count, including flags. Inspect or share the diagnostic readings before retrying. |
| `Game lost focus` | Return to Vintage Story and restart the script, then recalibrate. |
| `No guaranteed safe moves remain` | Normal in safe mode. Restart in assisted or automatic mode if you accept guessing. |
| `Exact probability search exceeded its limit` | The search was too complex; the script stopped without making that risky click. |
| A flag is provably safe | Stop, manually remove the incorrect flag, then restart and recalibrate. |
| Server did not reveal target / board changed | Check the game state; restart only if the game is still active. |

### Diagnostic files

The script saves files next to `script.py` when relevant errors occur:

- `minesweeper_debug.png` - captured board or approximate board area.
- `minesweeper_debug_grid.png` - calibration grid and row/column labels after tile recognition failures.
- `minesweeper_debug_readings.png` - recognized values after a solver error.
- `minesweeper_debug.txt` - solver error, entered mine count and recognized board (`?` = hidden, `F` = flag).

Not every error generates all four files. Use the files generated during the latest run.

## 6. Important limitations

- Automatic guessing can hit a mine and lose the game. Even safe mode depends on accurate screen recognition and correct settings; it is not a guarantee against software errors.
- Calculated probabilities assume valid clues, the correct total mine count and equally likely compatible mine layouts.
- Screen recognition is locked to Advanced Research 2.0.0. Other Minesweeper games are not supported, including classic Windows Minesweeper and websites. A change to this mod's tile colors, frame, or board size will make the script stop.
- When the terminal reports that all non-mine tiles appear open, check the game for your reward.
- Make sure gameplay automation is permitted by your multiplayer server's rules.

## Quick start (after installation)

```powershell
python -u script.py
```

Select difficulty, total mines and guess mode. Switch to the game, press F8 on the top-left and bottom-right tile centres, inspect the preview, then press F8 again. F9 stops the solver.
