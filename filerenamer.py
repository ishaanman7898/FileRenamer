import os
import ctypes
import shutil
import tkinter as tk
from tkinter import filedialog, messagebox
from tkinter import ttk
from ctypes import wintypes


def to_long_path(path):
    p = os.path.abspath(path)
    if p.startswith('\\\\?\\'):
        return p
    if p.startswith('\\\\'):
        return '\\\\?\\UNC' + p[1:]
    return '\\\\?\\' + p


def move_file_longpath(src, dst):
    """Rename/move file using Windows API which supports long paths."""
    src_lp = to_long_path(src)
    dst_lp = to_long_path(dst)
    MoveFileW = ctypes.windll.kernel32.MoveFileW
    MoveFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
    MoveFileW.restype = ctypes.c_bool
    res = MoveFileW(src_lp, dst_lp)
    if res:
        return True
    else:
        err = ctypes.GetLastError()
        # fallback to os.replace for normal paths
        try:
            os.replace(src, dst)
            return True
        except Exception as e:
            raise OSError(f"MoveFileW error {err}: {e}")


def delete_file_longpath(path):
    path_lp = to_long_path(path)
    DeleteFileW = ctypes.windll.kernel32.DeleteFileW
    DeleteFileW.argtypes = [ctypes.c_wchar_p]
    DeleteFileW.restype = ctypes.c_bool
    res = DeleteFileW(path_lp)
    if res:
        return True
    else:
        err = ctypes.GetLastError()
        try:
            os.remove(path)
            return True
        except Exception as e:
            raise OSError(f"DeleteFileW error {err}: {e}")


def send_to_recycle_bin(path):
    """Send a file to the Windows Recycle Bin using SHFileOperationW.
    Falls back to permanent delete on failure.
    """
    try:
        from ctypes import Structure, byref

        class SHFILEOPSTRUCTW(Structure):
            _fields_ = [
                ("hwnd", wintypes.HWND),
                ("wFunc", wintypes.UINT),
                ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR),
                ("fFlags", wintypes.FILEOP_FLAGS),
                ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", wintypes.LPVOID),
                ("lpszProgressTitle", wintypes.LPCWSTR),
            ]

        FO_DELETE = 0x0003
        FOF_ALLOWUNDO = 0x0040
        FOF_NOCONFIRMATION = 0x0010
        FOF_SILENT = 0x0004

        op = SHFILEOPSTRUCTW()
        op.hwnd = None
        op.wFunc = FO_DELETE
        # double-null terminated
        op.pFrom = os.path.abspath(path) + '\\0'
        op.pTo = None
        op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT

        res = ctypes.windll.shell32.SHFileOperationW(byref(op))
        if res == 0:
            return True
        # non-zero -> failure; fallback
    except Exception:
        pass
    # fallback: permanent delete
    return delete_file_longpath(path)


INVALID_CHARS = '<>:"/\\|?*'


def sanitize_name(name):
    # remove invalid Windows filename characters, then trim spaces/dots
    for ch in INVALID_CHARS:
        name = name.replace(ch, '_')
    name = name.strip(' .')
    return name


class FileRenamerApp:
    def __init__(self, root):
        self.root = root
        root.title('File Renamer — Long Path Helper')

        style = ttk.Style()
        try:
            style.theme_use('vista')
        except Exception:
            pass

        frm = ttk.Frame(root, padding=12)
        frm.pack(fill='both', expand=True)

        btn_frame = ttk.Frame(frm)
        btn_frame.pack(fill='x')

        ttk.Button(btn_frame, text='Select Files', command=self.select_files).pack(side='left')
        ttk.Button(btn_frame, text='Add Path', command=self.add_path).pack(side='left', padx=6)
        ttk.Button(btn_frame, text='Delete Selected', command=self.delete_selected).pack(side='right')

        self.tree = ttk.Treeview(frm, columns=('path', 'len'), show='headings', height=8)
        self.tree.heading('path', text='Path')
        self.tree.heading('len', text='Name length')
        self.tree.column('len', width=90, anchor='center')
        self.tree.pack(pady=8, fill='both', expand=True)

        lbl = ttk.Label(frm, text='New name (for selected file):')
        lbl.pack(anchor='w')
        self.name_entry = ttk.Entry(frm)
        self.name_entry.pack(fill='x')

        opt_frame = ttk.Frame(frm)
        opt_frame.pack(fill='x', pady=6)
        self.keep_ext = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt_frame, text='Keep original extension', variable=self.keep_ext).pack(side='left')
        self.auto_delete = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt_frame, text='Prompt to delete when new name < 25 chars', variable=self.auto_delete).pack(side='left', padx=8)
        ttk.Button(opt_frame, text='Apply Rename', command=self.apply_rename).pack(side='right')

        status = ttk.Label(root, text='Select a file, type a new name, then click Apply Rename', relief='sunken', anchor='w')
        status.pack(side='bottom', fill='x')
        self.status = status

        self.files = []

    def set_status(self, text):
        self.status.config(text=text)

    def select_files(self):
        paths = filedialog.askopenfilenames(title='Select files to rename')
        if not paths:
            return
        for p in paths:
            if p not in self.files:
                self.files.append(p)
                self.tree.insert('', 'end', values=(p, len(os.path.basename(p))))
        self.set_status(f'{len(self.files)} file(s) loaded')

    def add_path(self):
        p = filedialog.askopenfilename(title='Select a file (use if dialog can open long path)')
        if p:
            if p not in self.files:
                self.files.append(p)
                self.tree.insert('', 'end', values=(p, len(os.path.basename(p))))
            self.set_status('Path added')

    def delete_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo('No selection', 'Select a file in the list to delete')
            return
        item = sel[0]
        path = self.tree.item(item, 'values')[0]
        if not messagebox.askyesno('Confirm delete', f'Delete:\n{path}\n\nThis action can be reverted from the Recycle Bin if chosen.'):
            return
        try:
            # ask whether to send to Recycle Bin
            to_bin = messagebox.askyesno('Send to Recycle Bin?', 'Send to Recycle Bin (recommended)?')
            if to_bin:
                send_to_recycle_bin(path)
            else:
                delete_file_longpath(path)
            self.tree.delete(item)
            if path in self.files:
                self.files.remove(path)
            self.set_status('Deleted')
        except Exception as e:
            messagebox.showerror('Delete failed', str(e))
            self.set_status('Delete failed')

    def apply_rename(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo('No selection', 'Select a file in the list to rename')
            return
        item = sel[0]
        src = self.tree.item(item, 'values')[0]
        newname = self.name_entry.get().strip()
        if not newname:
            messagebox.showinfo('No name', 'Enter a new name')
            return
        newname = sanitize_name(newname)
        dirname = os.path.dirname(src)
        if self.keep_ext.get():
            _, ext = os.path.splitext(src)
            dst = os.path.join(dirname, newname + ext)
        else:
            dst = os.path.join(dirname, newname)

        if os.path.exists(dst):
            if not messagebox.askyesno('Overwrite?', f'{dst} exists. Overwrite?'):
                self.set_status('Rename cancelled')
                return

        try:
            move_file_longpath(src, dst)
            # update tree and files list
            self.tree.delete(item)
            self.tree.insert('', 'end', values=(dst, len(os.path.basename(dst))))
            # replace in files list
            try:
                idx = self.files.index(src)
                self.files[idx] = dst
            except ValueError:
                pass
            self.set_status('Rename successful')

            # If new name shorter than 25 chars, optionally prompt to delete
            short_name = os.path.splitext(os.path.basename(dst))[0]
            if self.auto_delete.get() and len(short_name) < 25:
                if messagebox.askyesno('Short name — delete?', f'New name "{short_name}" is under 25 characters. Delete this file now?'):
                    try:
                        send_to_recycle_bin(dst)
                        # remove from view and list
                        for it in self.tree.get_children():
                            if self.tree.item(it, 'values')[0] == dst:
                                self.tree.delete(it)
                                break
                        if dst in self.files:
                            self.files.remove(dst)
                        self.set_status('Renamed and deleted')
                    except Exception as e:
                        messagebox.showerror('Delete failed', str(e))
                        self.set_status('Rename succeeded; delete failed')
        except Exception as e:
            messagebox.showerror('Rename failed', str(e))
            self.set_status('Rename failed')


def main():
    root = tk.Tk()
    app = FileRenamerApp(root)
    root.mainloop()


if __name__ == '__main__':
    main()
