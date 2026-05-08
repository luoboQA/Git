# This file is part of wyag <https://wyag.thb.lt>
# Copyright (c) 2018-2023 Thibault Polge <thibault@thb.lt>
# All rights reserved
# 
# Wyag is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
# 
# Wyag is distributed in the hope that it will be useful, but WITHOUT
# ANY WARRANTY; without even the implied warranty of MERCHANTABILITY
# or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU General Public
# License for more details.
# 
# You should have received a copy of the GNU General Public License
# along with Wyag.  If not, see <https://www.gnu.org/licenses/>.
#

import argparse # 命令行参数解析

import configparser # 读写 INI 配置文件（如 .git/config）

from datetime import datetime # 处理时间戳

try:
    import grp, pwd # 导入 Unix/Linux 特有的用户/组管理模块
except ModuleNotFoundError: 
    pass # These modules are not available on Windows

from fnmatch import fnmatch #用于 Unix shell 风格的通配符匹配

import hashlib # SHA-1 哈希计算

from math import ceil  # 向上取整（用于索引文件对齐）

import os # 文件系统路径操作

import re # 正则表达式（用于对象引用解析）

import sys # 系统相关功能，如命令行参数

import zlib # zlib 压缩/解压缩（Git 对象存储格式）

# 创建主解析器
argparser = argparse.ArgumentParser(description="The stupidest content tracker")

# 添加子命令解析器（对应 git 的各种命令）
argsubparsers = argparser.add_subparsers(title="Commands", dest="command")
argsubparsers.required = True # 必须指定一个子命令

# ============================================================
# 主函数 解析命令行参数并调用对应的命令处理函数"""
# ============================================================
def main(argv=sys.argv[1:]):
    args = argparser.parse_args(argv)
    match args.command:
        case "add"          : cmd_add(args)
        case "cat-file"     : cmd_cat_file(args)
        case "check-ignore" : cmd_check_ignore(args)
        case "checkout"     : cmd_checkout(args)
        case "commit"       : cmd_commit(args)
        case "hash-object"  : cmd_hash_object(args)
        case "init"         : cmd_init(args)
        case "log"          : cmd_log(args)
        case "ls-files"     : cmd_ls_files(args)
        case "ls-tree"      : cmd_ls_tree(args)
        case "rev-parse"    : cmd_rev_parse(args)
        case "rm"           : cmd_rm(args)
        case "show-ref"     : cmd_show_ref(args)
        case "status"       : cmd_status(args)
        case "tag"          : cmd_tag(args)
        case _              : print("Bad command.")

# ============================================================
# 仓库（Repository）相关类和函数
# ============================================================

class GitRepository (object):
    """A git repository
    
    一个 Git 仓库包含：
    - worktree: 工作目录（用户实际编辑文件的地方）
    - gitdir:   Git 目录（.git 文件夹，存储版本控制元数据）
    - conf:     仓库配置文件（.git/config）
    """

    worktree = None
    gitdir = None
    conf = None

    def __init__(self, path, force=False):
        """初始化仓库对象
        
        Args:
            path: 仓库根目录路径
            force: 是否强制创建（跳过有效性检查）
        """
        self.worktree = path
        self.gitdir = os.path.join(path, ".git")

         # 如果不是强制模式，检查 .git 目录是否存在
        if not (force or os.path.isdir(self.gitdir)):
            raise Exception(f"Not a Git repository {path}")

        # Read configuration file in .git/config
        self.conf = configparser.ConfigParser()
        cf = repo_file(self, "config") # 获取配置文件路径

        if cf and os.path.exists(cf):
            self.conf.read([cf])
        elif not force:
            raise Exception("Configuration file missing")
        
        # 检查仓库格式版本（必须为 0）
        if not force:
            vers = int(self.conf.get("core", "repositoryformatversion"))
            if vers != 0:
                raise Exception(f"Unsupported repositoryformatversion: {vers}")

def repo_path(repo, *path):
    """构建 .git 目录下的完整路径
    
    例如：repo_path(repo, "objects", "ab", "1234") 
    返回：.git/objects/ab/1234
    """
    return os.path.join(repo.gitdir, *path)

def repo_file(repo, *path, mkdir=False):
    """获取 .git 目录下文件的路径，可选地创建父目录
    
    Args:
        mkdir: 是否创建文件所在的目录
    """
    # 先确保父目录存在（如果 mkdir=True）
    if repo_dir(repo, *path[:-1], mkdir=mkdir):
        return repo_path(repo, *path)
    
def repo_dir(repo, *path, mkdir=False):
    """获取 .git 目录下目录的路径，可选地创建该目录
    
    Returns:
        目录路径，如果目录不存在且 mkdir=False 则返回 None
    """
    path = repo_path(repo, *path)

    if os.path.exists(path):
        if os.path.isdir(path):
            return path
        else:
            raise Exception(f"Not a directory {path}")

    if mkdir:
        os.makedirs(path)  # 创建目录（包括必要的父目录）
        return path
    else:
        return None

def repo_create(path):
    """创建一个新的 Git 仓库
    
    创建标准的 Git 目录结构：
    - .git/objects/    对象存储
    - .git/refs/heads/ 分支引用
    - .git/refs/tags/  标签引用
    - .git/HEAD        当前 HEAD 指针
    - .git/config      仓库配置
    - .git/description 仓库描述
    """
    repo = GitRepository(path, True)  # force=True 跳过存在性检查

    # 检查目标路径：要么不存在，要么是空目录
    if os.path.exists(repo.worktree):
        if not os.path.isdir(repo.worktree):
            raise Exception(f"{path} is not a directory!")
        if os.path.exists(repo.gitdir) and os.listdir(repo.gitdir):
            raise Exception(f"{path} is not empty!")
    else:
        os.makedirs(repo.worktree)  # 创建工作目录

    # 创建必要的子目录（branches 是 Git 遗留目录，如今很少使用）
    assert repo_dir(repo, "branches", mkdir=True)
    assert repo_dir(repo, "objects", mkdir=True)   # 对象数据库
    assert repo_dir(repo, "refs", "tags", mkdir=True)   # 标签
    assert repo_dir(repo, "refs", "heads", mkdir=True)  # 本地分支

    # 创建 description 文件
    with open(repo_file(repo, "description"), "w") as f:
        f.write("Unnamed repository; edit this file 'description' to name the repository.\n")

    # 创建 HEAD 文件，初始指向 master 分支
    with open(repo_file(repo, "HEAD"), "w") as f:
        f.write("ref: refs/heads/master\n")

    # 创建配置文件
    with open(repo_file(repo, "config"), "w") as f:
        config = repo_default_config()
        config.write(f)

    return repo

def repo_default_config():
    """生成默认的仓库配置
    
    [core]
        repositoryformatversion = 0  # 仓库格式版本
        filemode = false             # 不跟踪文件权限变化
        bare = false                 # 这是一个普通仓库（有工作目录）
    """
    ret = configparser.ConfigParser()

    ret.add_section("core")
    ret.set("core", "repositoryformatversion", "0")
    ret.set("core", "filemode", "false")
    ret.set("core", "bare", "false")

    return ret

def repo_find(path=".", required=True):
    """从给定路径向上查找 Git 仓库根目录
    
    从当前目录开始，逐级向上查找包含 .git 子目录的路径
    
    Args:
        path: 起始查找路径
        required: 如果为 True 且找不到仓库则抛出异常
    
    Returns:
        GitRepository 对象，或 None（如果 required=False 且未找到）
    """
    path = os.path.realpath(path)  # 解析符号链接，得到绝对路径

    # 如果当前目录包含 .git，说明这就是仓库根目录
    if os.path.isdir(os.path.join(path, ".git")):
        return GitRepository(path)

    # 向上查找父目录
    parent = os.path.realpath(os.path.join(path, ".."))

    if parent == path:  # 已到达根目录（/.. 还是 /）
        if required:
            raise Exception("No git directory.")
        else:
            return None

    # 递归向上查找
    return repo_find(parent, required)

# ============================================================
# Git 对象系统（核心：内容寻址存储）
# ============================================================

class GitObject (object):
    """Git 对象的抽象基类
    
    Git 有四种对象类型：
    - blob:   文件内容
    - tree:   目录结构（文件名到 blob/tree 的映射）
    - commit: 提交记录
    - tag:    标签
    
    所有对象都遵循相同的存储格式：
    [类型] [空格] [大小] [\0] [数据内容]
    然后整体用 zlib 压缩存储
    """
    def __init__(self, data=None):
        """初始化对象
        
        Args:
            data: 如果提供，则从数据反序列化；否则创建空对象
        """
        if data != None:
            self.deserialize(data)
        else:
            self.init()

    def serialize(self, repo):
        """序列化对象为字节串（子类必须实现）"""
        raise Exception("Unimplemented!")

    def deserialize(self, data):
        """从字节串反序列化对象（子类必须实现）"""
        raise Exception("Unimplemented!")

    def init(self):
        """初始化空对象（子类可选实现）"""
        pass

def object_read(repo, sha):
    """从仓库读取指定 SHA-1 的对象
    
    Args:
        repo: GitRepository 对象
        sha:  40 位十六进制 SHA-1 哈希值
    
    Returns:
        GitObject 子类的实例（类型由对象内容决定）
    """
    
    # 根据 SHA-1 构建对象文件路径
    # 规则：前 2 个字符作为目录名，后 38 个字符作为文件名
    path = repo_file(repo, "objects", sha[0:2], sha[2:])

    if not os.path.isfile(path):
        return None
    

    with open (path, "rb") as f: # 读取原始字节，返回 bytes 对象
        raw = zlib.decompress(f.read()) # 解压缩

    # 解析对象头：找到第一个空格
        x = raw.find(b' ')
        fmt = raw[0:x] # 对象类型


    # 解析对象大小：找到空字节
        y = raw.find(b'\x00', x)
        size = int(raw[x:y].decode("ascii"))
    # 验证大小是否匹配
        if size != len(raw)-y-1:
            raise Exception(f"Malformed object {sha}: bad length")

    # 根据类型选择对应的类
        match fmt:
            case b'commit' : c=GitCommit
            case b'tree'   : c=GitTree
            case b'tag'    : c=GitTag
            case b'blob'   : c=GitBlob
            case _:
                raise Exception(f"Unknown type {fmt.decode('ascii')} for object {sha}")

    # 实例化对象（传入数据部分）
        return c(raw[y+1:])

def object_write(obj, repo=None):
    """将对象写入仓库（如果 repo 不为 None）
    
    Args:
        obj:  要写入的 GitObject 实例
        repo: 目标仓库（如果为 None，只计算哈希不写入）
    
    Returns:
        对象的 SHA-1 哈希值
    """
    # 序列化对象数据
    data = obj.serialize()
    
    # 构建对象完整内容：类型 + 空格 + 大小 + 空字节 + 数据，编码为字节串
    result = obj.fmt + b' ' + str(len(data)).encode() + b'\x00' + data
    
    # 计算 SHA-1 哈希
    sha = hashlib.sha1(result).hexdigest()

    if repo:
        # 确定存储路径
        path = repo_file(repo, "objects", sha[0:2], sha[2:], mkdir=True)

        # 如果文件不存在才写入（避免重复写入）
        if not os.path.exists(path):
            with open(path, 'wb') as f:
                f.write(zlib.compress(result))  # 压缩后写入
    
    return sha

# ============================================================
# Blob 对象（存储文件内容）
# ============================================================
class GitBlob(GitObject):
    """Blob 对象：存储文件原始内容，没有内部结构"""
    fmt=b'blob'

    def serialize(self):
        return self.blobdata

    def deserialize(self, data):
        self.blobdata = data # 直接存储原始字节串

# ============================================================
# init 命令
# ============================================================
argsp = argsubparsers.add_parser("init", help="Initialize a new Git repository")

argsp.add_argument("path",
                   metavar="directory",
                   nargs="?",
                   default=".",
                   help="Where to create the repository.")

def cmd_init(args):
    repo_create(args.path)


# ============================================================
# cat-file 命令（查看对象内容）
# ============================================================
argsp = argsubparsers.add_parser("cat-file",
                                 help="Provide content of repository objects")

argsp.add_argument("type",
                   metavar="type",
                   choices=["blob", "commit", "tag", "tree"],
                   help="Specify the type")

argsp.add_argument("object",
                   metavar="object",
                   help="The object to display")

def cmd_cat_file(args):
    repo = repo_find()
    cat_file(repo, args.object, fmt=args.type.encode()) #解码为字节串，最终效果呈现由终端决定（如 UTF-8）

def cat_file(repo, obj, fmt=None):
    obj = object_read(repo, object_find(repo, obj, fmt=fmt)) # object_find 根据 fmt 查找对象，返回 SHA-1；object_read 根据 SHA-1 读取对象内容并实例化对象
    sys.stdout.buffer.write(obj.serialize()) # 直接输出原始字节串

# ============================================================
# hash-object 命令（创建对象）
# ============================================================
argsp = argsubparsers.add_parser(
    "hash-object",
    help="Compute object ID and optionally creates a blob from a file")

# -t 指定创建对象的类型（blob、commit、tag、tree），默认为 blob
argsp.add_argument("-t",
                   metavar="type",
                   dest="type",
                   choices=["blob", "commit", "tag", "tree"],
                   default="blob",
                   help="Specify the type")

# -w 对象数据库.git/objects/；如果不指定，则只计算哈希值但不写入
argsp.add_argument("-w", 
                   dest="write",
                   action="store_true",
                   help="Actually write the object into the database")

argsp.add_argument("path",
                   help="Read object from <file>")

def cmd_hash_object(args):
    if args.write:
        repo = repo_find()
    else:
        repo = None

    with open(args.path, "rb") as fd:
        sha = object_hash(fd, args.type.encode(), repo)
        print(sha)

def object_hash(fd, fmt, repo=None):
    """ Hash object, writing it to repo if provided."""
    data = fd.read()

    #     根据类型选择构造函数
    match fmt:
        case b'commit' : obj=GitCommit(data)
        case b'tree'   : obj=GitTree(data)
        case b'tag'    : obj=GitTag(data)
        case b'blob'   : obj=GitBlob(data)
        case _: raise Exception(f"Unknown type {fmt}!")

    return object_write(obj, repo)

# ============================================================
# 键值列表格式解析器（用于 Commit 和 Tag 对象）
# ============================================================
def kvlm_parse(raw, start=0, dct=None):
    """解析键值列表格式（Key-Value List with Message）
    
    Commit 和 Tag 对象使用这种格式：
        key1 value1
        key2 value2
                              ← 空行分隔
        消息内容...
    
    特殊规则：
    - 续行以空格开头（需要去掉该空格）
    - 同个 key 可以出现多次（如 merge commit 的多个 parent）
    
    Args:
        raw:   原始字节数据
        start: 解析起始位置
        dct:   存储解析结果的字典
    
    Returns:
        解析后的字典，消息存储在 None 键下
    """
    if not dct:
        dct = dict()  # 注意：不能写成 dct={} 作为默认参数，否则会共享

    # 查找下一个空格和换行符
    spc = raw.find(b' ', start)
    nl = raw.find(b'\n', start)

    # 基本情况：遇到空行（换行在空格之前），说明后面是消息
    if (spc < 0) or (nl < spc):
        assert nl == start
        dct[None] = raw[start+1:]  # 消息存储在 None 键下
        return dct

    # 递归情况：解析一个键值对
    key = raw[start:spc]

    # 找到值的结束位置（处理续行：以空格开头的行）
    end = start
    while True:
        end = raw.find(b'\n', end + 1)
        if raw[end + 1] != ord(' '):
            break

    # 提取值，并去掉续行开头的空格
    value = raw[spc + 1:end].replace(b'\n ', b'\n')

    # 处理重复键（如 parent 可能出现多次）
    if key in dct:           # 键已经存在
        if type(dct[key]) == list:   # 已经是列表
            dct[key].append(value)   # 直接追加到列表
        else:                        # 还不是列表（单个值）
            dct[key] = [dct[key], value]  # 转换为列表，包含原来的值和新的值
    else:                    # 新键
        dct[key] = value     # 直接赋值

    return kvlm_parse(raw, start=end + 1, dct=dct)


def kvlm_serialize(kvlm):
    """序列化键值列表格式
    
    Args:
        kvlm: 字典，None 键对应消息内容
    
    Returns:
        序列化后的字节串
    """
    ret = b''

    # 先输出所有键值对
    for k in kvlm.keys():
        if k is None:
            continue  # 消息稍后处理
        val = kvlm[k]
        if type(val) != list:
            val = [val]

        for v in val:
            # 续行：将换行符替换为换行+空格
            ret += k + b' ' + (v.replace(b'\n', b'\n ')) + b'\n'

    # 空行分隔
    ret += b'\n'
    # 消息内容
    ret += kvlm[None]

    return ret

# ============================================================
# Commit 对象
# ============================================================
class GitCommit(GitObject):
    """Commit 对象：表示一次提交
    
    包含：
    - tree:      根树对象的 SHA-1
    - parent:    父提交的 SHA-1（可以有多个）
    - author:    作者
    - committer: 提交者
    - gpgsig:    GPG 签名（可选）
    - 消息内容
    """
    fmt = b'commit'

    def deserialize(self, data):
        self.kvlm = kvlm_parse(data)

    def serialize(self):
        return kvlm_serialize(self.kvlm)

    def init(self):
        self.kvlm = dict()


# ============================================================
# log 命令（生成提交历史图）
# ============================================================

argsp = argsubparsers.add_parser("log", help="Display history of a given commit.")
argsp.add_argument("commit",
                   default="HEAD",
                   nargs="?",
                   help="Commit to start at.")


def cmd_log(args):
    """log 命令入口：生成 Graphviz DOT 格式的提交历史图"""
    repo = repo_find()

    print("digraph wyaglog{")
    print("  node[shape=rect]")
    log_graphviz(repo, object_find(repo, args.commit), set())
    print("}")


def log_graphviz(repo, sha, seen):
    """递归遍历提交历史，生成 Graphviz DOT 语句
    
    Args:
        sha:   当前提交的 SHA-1
        seen:  已访问的提交集合（用于防止循环）
    """
    if sha in seen:
        return
    seen.add(sha)

    commit = object_read(repo, sha)
    message = commit.kvlm[None].decode("utf8").strip()
    message = message.replace("\\", "\\\\")
    message = message.replace("\"", "\\\"")

    # 只显示第一行消息
    if "\n" in message:
        message = message[:message.index("\n")]

    print(f"  c_{sha} [label=\"{sha[0:7]}: {message}\"]")
    assert commit.fmt == b'commit'

    if b'parent' not in commit.kvlm.keys():
        return  # 初始提交，没有父节点

    parents = commit.kvlm[b'parent']
    if type(parents) != list:
        parents = [parents]

    for p in parents:
        p = p.decode("ascii")
        print(f"  c_{sha} -> c_{p};")
        log_graphviz(repo, p, seen)

# ============================================================
# Tree 对象（目录结构）
# ============================================================
class GitTreeLeaf:
    """Tree 对象中的一个条目
    
    每个条目表示一个文件或子目录：
    - mode: 文件模式（如 100644 表示普通文件）
    - path: 文件名（不含路径）
    - sha:  对象哈希
    """
    def __init__(self, mode, path, sha):
        self.mode = mode
        self.path = path
        self.sha = sha


def tree_parse_one(raw, start=0):
    """解析一个 tree 条目
    
    Tree 条目格式（二进制）：
    [mode] [空格] [路径] [\0] [20字节 SHA-1]
    
    Returns:
        (新位置, GitTreeLeaf)
    """
    # 找到空格的位罝
    x = raw.find(b' ', start)
    assert x - start == 5 or x - start == 6

    # 读取 mode（文件权限）
    mode = raw[start:x]
    if len(mode) == 5:
        mode = b"0" + mode  # 统一为 6 位

    # 找到空字节
    y = raw.find(b'\x00', x)
    path = raw[x+1:y]

    # 读取 SHA-1（20 字节二进制）
    raw_sha = int.from_bytes(raw[y+1:y+21], "big")
    sha = format(raw_sha, "040x")  # 转为 40 位十六进制

    return y + 21, GitTreeLeaf(mode, path.decode("utf8"), sha)


def tree_parse(raw):
    """解析完整的 tree 对象"""
    pos = 0
    max_len = len(raw)
    ret = list()
    while pos < max_len:
        pos, data = tree_parse_one(raw, pos)
        ret.append(data)
    return ret


def tree_leaf_sort_key(leaf):
    """生成 tree 条目的排序键
    
    Git 的特殊排序规则：
    - 条目按名称排序
    - 但目录的名称后要加 '/' 再比较
    - 这样使得目录会排在同名的文件之后（因为 '/' > '.'）
    """
    if leaf.mode.startswith(b"4"):  # 目录（mode 以 4 开头，如 040000）
        return leaf.path + "/"
    else:
        return leaf.path


def tree_serialize(obj):
    """序列化 tree 对象
    
    必须先排序，确保相同内容的对象产生相同的哈希
    """
    obj.items.sort(key=tree_leaf_sort_key)
    ret = b''
    for i in obj.items:
        ret += i.mode
        ret += b' '
        ret += i.path.encode("utf8")
        ret += b'\x00'
        sha_bytes = int(i.sha, 16).to_bytes(20, byteorder="big")
        ret += sha_bytes
    return ret


class GitTree(GitObject):
    """Tree 对象：目录结构
    
    将 blob 和子 tree 组织成树状结构，描述一个目录的快照
    """
    fmt = b'tree'

    def deserialize(self, data):
        self.items = tree_parse(data)

    def serialize(self):
        return tree_serialize(self)

    def init(self):
        self.items = list()


# ============================================================
# ls-tree 命令（列出 tree 内容）
# ============================================================

argsp = argsubparsers.add_parser("ls-tree", help="Pretty-print a tree object.")
argsp.add_argument("-r",
                   dest="recursive",
                   action="store_true",
                   help="Recurse into sub-trees")
argsp.add_argument("tree",
                   help="A tree-ish object.")


def cmd_ls_tree(args):
    """ls-tree 命令入口"""
    repo = repo_find()
    ls_tree(repo, args.tree, args.recursive)


def ls_tree(repo, ref, recursive=None, prefix=""):
    """递归列出 tree 的内容
    
    Args:
        ref:       tree 对象引用（可以是 commit/tree/tag 的 SHA-1 或引用名）
        recursive: 是否递归显示子目录
        prefix:    当前路径前缀（用于递归时拼接完整路径）
    """
    sha = object_find(repo, ref, fmt=b"tree")
    obj = object_read(repo, sha)
    
    for item in obj.items:
        # 解析 mode 的前缀来确定类型
        if len(item.mode) == 5:
            type_code = item.mode[0:1]
        else:
            type_code = item.mode[0:2]

        match type_code:
            case b'04': obj_type = "tree"
            case b'10': obj_type = "blob"   # 普通文件
            case b'12': obj_type = "blob"   # 符号链接
            case b'16': obj_type = "commit" # 子模块
            case _: raise Exception(f"Weird tree leaf mode {item.mode}")

        # 使用 6 位 mode，不足前面补 0
        mode_str = '0' * (6 - len(item.mode)) + item.mode.decode('ascii')
        
        if not (recursive and obj_type == 'tree'):
            # 普通条目，直接输出
            print(f"{mode_str} {obj_type} {item.sha}\t{os.path.join(prefix, item.path)}")
        else:
            # 递归处理子目录
            ls_tree(repo, item.sha, recursive, os.path.join(prefix, item.path))


# ============================================================
# checkout 命令（恢复文件到工作目录）
# ============================================================

argsp = argsubparsers.add_parser("checkout", help="Checkout a commit inside of a directory.")
argsp.add_argument("commit", help="The commit or tree to checkout.")
argsp.add_argument("path", help="The EMPTY directory to checkout on.")


def cmd_checkout(args):
    """checkout 命令入口"""
    repo = repo_find()

    obj = object_read(repo, object_find(repo, args.commit))

    # 如果是 commit 对象，获取它的 tree
    if obj.fmt == b'commit':
        obj = object_read(repo, obj.kvlm[b'tree'].decode("ascii"))

    # 验证目标目录是空的（安全措施）
    if os.path.exists(args.path):
        if not os.path.isdir(args.path):
            raise Exception(f"Not a directory {args.path}!")
        if os.listdir(args.path):
            raise Exception(f"Not empty {args.path}!")
    else:
        os.makedirs(args.path)

    tree_checkout(repo, obj, os.path.realpath(args.path))


def tree_checkout(repo, tree, path):
    """递归地将 tree 中的文件写入工作目录
    
    Args:
        tree: GitTree 对象
        path: 目标目录路径
    """
    for item in tree.items:
        obj = object_read(repo, item.sha)
        dest = os.path.join(path, item.path)

        if obj.fmt == b'tree':
            # 创建子目录并递归处理
            os.mkdir(dest)
            tree_checkout(repo, obj, dest)
        elif obj.fmt == b'blob':
            # 写入文件内容
            with open(dest, 'wb') as f:
                f.write(obj.blobdata)
        # 符号链接暂不支持


# ============================================================
# 引用（References）系统：分支、标签、HEAD
# ============================================================

def ref_resolve(repo, ref):
    """解析引用，返回最终的 SHA-1 哈希
    
    引用可以是：
    - 直接引用：直接存储哈希值
    - 间接引用：以 "ref: " 开头，指向另一个引用
    
    Args:
        ref: 引用路径（如 "HEAD" 或 "refs/heads/master"）
    
    Returns:
        SHA-1 哈希，或 None（如果引用不存在）
    """
    path = repo_file(repo, ref)

    if not os.path.isfile(path):
        return None

    with open(path, 'r') as fp:
        data = fp.read()[:-1]  # 去掉末尾换行符

    if data.startswith("ref: "):
        return ref_resolve(repo, data[5:])  # 递归解析间接引用
    else:
        return data


def ref_list(repo, path=None):
    """递归扫描 .git/refs/ 目录，将所有引用组织成嵌套字典
    
    Returns:
        嵌套字典，键为引用名，值为哈希或子字典
    """
    # 1. 第一次调用时，从 refs 目录开始
    if not path:
        path = repo_dir(repo, "refs")  # .git/refs/
    
    ret = dict()  # 返回的嵌套字典
    
    # 2. 遍历目录中的所有文件/子目录
    for f in sorted(os.listdir(path)):
        child_path = os.path.join(path, f)
        
        if os.path.isdir(child_path):
            # 是目录 → 递归，结果作为子字典
            ret[f] = ref_list(repo, child_path)
        else:
            # 是文件 → 解析引用内容，得到 SHA
            ret[f] = ref_resolve(repo, child_path)
    
    return ret

# ============================================================
# show-ref 命令（列出所有引用）
# ============================================================

argsp = argsubparsers.add_parser("show-ref", help="List references.")


def cmd_show_ref(args):
    """show-ref 命令入口"""
    repo = repo_find()
    refs = ref_list(repo)
    show_ref(repo, refs, prefix="refs")


def show_ref(repo, refs, with_hash=True, prefix=""):
    """递归显示引用
    
    Args:
        with_hash: 是否显示哈希值
        prefix:    当前路径前缀
    """
    if prefix:
        prefix = prefix + '/'
    for k, v in refs.items():
        if type(v) == str and with_hash:
            print(f"{v} {prefix}{k}")
        elif type(v) == str:
            print(f"{prefix}{k}")
        else:
            show_ref(repo, v, with_hash=with_hash, prefix=f"{prefix}{k}")

# ============================================================
# Tag 对象和标签命令
# ============================================================

class GitTag(GitCommit):
    """Tag 对象：带注释的标签
    
    格式与 Commit 类似，包含：
    - object:  目标对象的 SHA-1
    - type:    目标类型（commit/tree/blob）
    - tag:     标签名
    - tagger:  创建者信息
    - 消息内容
    """
    fmt = b'tag'


argsp = argsubparsers.add_parser(
    "tag",
    help="List and create tags")
argsp.add_argument("-a",
                   action="store_true",
                   dest="create_tag_object",
                   help="Whether to create a tag object")
argsp.add_argument("name",
                   nargs="?",
                   help="The new tag's name")
argsp.add_argument("object",
                   default="HEAD",
                   nargs="?",
                   help="The object the new tag will point to")


def cmd_tag(args):
    """tag 命令入口"""
    repo = repo_find()

    if args.name:
        # 创建新标签
        tag_create(repo,
                   args.name,
                   args.object,
                   create_tag_object=args.create_tag_object)
    else:
        # 列出已有标签
        refs = ref_list(repo)
        show_ref(repo, refs["tags"], with_hash=False)


def tag_create(repo, name, ref, create_tag_object=False):
    """创建标签
    
    Args:
        create_tag_object: True 创建带注释的标签对象，False 创建轻量标签
    """
    sha = object_find(repo, ref)

    if create_tag_object:
        # 创建 tag 对象
        tag = GitTag()
        tag.kvlm = dict()
        tag.kvlm[b'object'] = sha.encode()
        tag.kvlm[b'type'] = b'commit'
        tag.kvlm[b'tag'] = name.encode()
        tag.kvlm[b'tagger'] = b'Wyag <wyag@example.com>'
        tag.kvlm[None] = b"A tag generated by wyag, which won't let you customize the message!\n"
        tag_sha = object_write(tag, repo)
        # 创建引用指向 tag 对象
        ref_create(repo, "tags/" + name, tag_sha)
    else:
        # 创建轻量标签（直接指向目标对象）
        ref_create(repo, "tags/" + name, sha)


def ref_create(repo, ref_name, sha):
    """创建一个新的引用"""
    with open(repo_file(repo, "refs/" + ref_name), 'w') as fp:
        fp.write(sha + "\n")


# ============================================================
# 对象引用解析（支持多种引用格式）
# ============================================================

def object_resolve(repo, name):
    """将名称解析为可能的 SHA-1 列表
    
    支持的名称格式：
    - HEAD
    - 完整的 40 位 SHA-1
    - 短 SHA-1（4-40 位）
    - 标签名（refs/tags/）
    - 分支名（refs/heads/）
    - 远程分支（refs/remotes/）
    
    Returns:
        所有匹配的 SHA 列表
        SHA-1 列表（可能多个，如短哈希有歧义时）
    """
    candidates = list() # 存储匹配到的 SHA
    hashRE = re.compile(r"^[0-9A-Fa-f]{4,40}$") # 匹配 4-40 位十六进制字符串

    # 空名称不合法, 返回 None
    if not name.strip():
        return None

    # 处理 HEAD
    if name == "HEAD":
        return [ref_resolve(repo, "HEAD")]

    # 尝试作为4-40 位十六进制字符串哈希值解析
    if hashRE.match(name):  # 符合十六进制格式
        name = name.lower()
        prefix = name[0:2]   # 前2位作为目录名
        path = repo_dir(repo, "objects", prefix, mkdir=False)
        if path:
            rem = name[2:]   # 剩下的部分
            for f in os.listdir(path):  # 遍历目录中的文件
                if f.startswith(rem):   # 匹配前缀
                    candidates.append(prefix + f)

    # 尝试作为标签
    as_tag = ref_resolve(repo, "refs/tags/" + name)
    if as_tag:
        candidates.append(as_tag)

    # 尝试作为分支
    as_branch = ref_resolve(repo, "refs/heads/" + name)
    if as_branch:
        candidates.append(as_branch)

    # 尝试作为远程分支
    as_remote_branch = ref_resolve(repo, "refs/remotes/" + name)
    if as_remote_branch:
        candidates.append(as_remote_branch)

    return candidates


def object_find(repo, name, fmt=None, follow=True):
    """查找名称对应的对象 SHA-1
    
    Args:
        fmt:    要求的对象类型（如 b'commit'）
        follow: 是否跟随标签引用
    
    Returns:
        唯一的 SHA-1，如果名称有歧义或找不到则抛出异常
    """
    sha_list = object_resolve(repo, name)

    if not sha_list:
        raise Exception(f"No such reference {name}.")

    if len(sha_list) > 1:
        raise Exception(f"Ambiguous reference {name}: Candidates are:\n - {'\n - '.join(sha_list)}.")

    sha = sha_list[0]

    # 场景1：不需要验证类型（fmt=None）
    # 只需要 SHA，不需要读取对象内容
    if not fmt:
        return sha

    # 场景2：需要验证类型（fmt 有值）
    # 必须读取对象才能知道它的类型
    # 进入下面的 while 循环
    while True:
        obj = object_read(repo, sha)

        # 情况1：类型匹配 → 成功返回
        if obj.fmt == fmt:
            return sha

        # 情况2：不跟随引用,只看当前对象 → 失败返回
        if not follow:
            return None

        # 情况3：是 tag 对象 → 跟随到它指向的对象
        if obj.fmt == b'tag':
            sha = obj.kvlm[b'object'].decode("ascii")
        
        # 情况4：是 commit，但想要 tree → 转换
        elif obj.fmt == b'commit' and fmt == b'tree':
            sha = obj.kvlm[b'tree'].decode("ascii")
        
        # 情况5：其他情况 → 无法转换，失败返回
        else:
            return None

# ============================================================
# rev-parse 命令（解析引用为 SHA-1）
# ============================================================

argsp = argsubparsers.add_parser(
    "rev-parse",
    help="Parse revision (or other objects) identifiers")
argsp.add_argument("--wyag-type",
                   metavar="type",
                   dest="type",
                   choices=["blob", "commit", "tag", "tree"],
                   default=None,
                   help="Specify the expected type")
argsp.add_argument("name",
                   help="The name to parse")


def cmd_rev_parse(args):
    """rev-parse 命令入口"""
    if args.type:
        fmt = args.type.encode()
    else:
        fmt = None

    repo = repo_find()
    print(object_find(repo, args.name, fmt, follow=True))

# ============================================================
# 索引/暂存区（Staging Area）相关
# ============================================================
class GitIndexEntry:
    """索引条目：表示暂存区中的一个文件
    
    存储文件元数据和内容哈希，用于加速状态比较
    """
    def __init__(self, ctime=None, mtime=None, dev=None, ino=None,
                 mode_type=None, mode_perms=None, uid=None, gid=None,
                 fsize=None, sha=None, flag_assume_valid=None,
                 flag_stage=None, name=None):
        self.ctime = ctime           # 创建时间（秒, 纳秒）
        self.mtime = mtime           # 修改时间（秒, 纳秒）
        self.dev = dev               # 设备 ID
        self.ino = ino               # inode 号
        self.mode_type = mode_type   # 类型：1000=文件, 1010=符号链接, 1110=gitlink
        self.mode_perms = mode_perms # 权限位
        self.uid = uid               # 用户 ID
        self.gid = gid               # 组 ID
        self.fsize = fsize           # 文件大小
        self.sha = sha               # blob 对象哈希
        self.flag_assume_valid = flag_assume_valid  # assume-valid 标志,跳过检查，保证文件未修改
        self.flag_stage = flag_stage # 合并时的 stage 编号，标记文件在合并时的状态，用于处理冲突,0=正常,1=父1版本,2=父2版本,3=父1和父2版本都存在
        """
        初始状态（共同祖先）：
        hello.txt = "hello"

    master 分支           feature 分支
        │                     │
        ↓                     ↓
   改为 "hello Git"       改为 "hello Python"
        │                     │
        └──────┬──────────────┘
               ↓
         执行 git merge feature  //to be implemented
               ↓
         产生冲突！三个 stage 都出现
        """
        self.name = name             # 相对于工作目录的路径


class GitIndex:
    """索引文件（.git/index）的抽象
    
    索引是一个暂存区，记录了下一次提交将要包含的文件
    """
    def __init__(self, version=2, entries=None):
        self.version = version  # 索引格式版本
        self.entries = entries if entries else list()


def index_read(repo):
    """读取索引文件
    
    索引文件格式（版本 2）：
    - 12 字节头部：DIRC签名 + 版本号 + 条目数量
    - 每个条目：62 字节 + 变长文件名 + 对齐填充
    """
    index_file = repo_file(repo, "index")

    if not os.path.exists(index_file):
        return GitIndex()  # 新仓库没有索引

    with open(index_file, 'rb') as f:
        raw = f.read()

    # 解析头部
    header = raw[:12]
    signature = header[:4]
    assert signature == b"DIRC"  
    version = int.from_bytes(header[4:8], "big")
    assert version == 2, "wyag only supports index file version 2"
    count = int.from_bytes(header[8:12], "big")

    entries = list()
    content = raw[12:]
    idx = 0

    for i in range(count):
        # 读取各字段（详见 Git 索引格式规范）
        ctime_s = int.from_bytes(content[idx:idx+4], "big")
        ctime_ns = int.from_bytes(content[idx+4:idx+8], "big")
        mtime_s = int.from_bytes(content[idx+8:idx+12], "big")
        mtime_ns = int.from_bytes(content[idx+12:idx+16], "big")
        dev = int.from_bytes(content[idx+16:idx+20], "big")
        ino = int.from_bytes(content[idx+20:idx+24], "big")
        unused = int.from_bytes(content[idx+24:idx+26], "big")
        assert 0 == unused
        
        mode = int.from_bytes(content[idx+26:idx+28], "big")
        mode_type = mode >> 12
        mode_perms = mode & 0b0000000111111111
        
        uid = int.from_bytes(content[idx+28:idx+32], "big")
        gid = int.from_bytes(content[idx+32:idx+36], "big")
        fsize = int.from_bytes(content[idx+36:idx+40], "big")
        
        sha = format(int.from_bytes(content[idx+40:idx+60], "big"), "040x")
        
        flags = int.from_bytes(content[idx+60:idx+62], "big")
        flag_assume_valid = (flags & 0b1000000000000000) != 0
        flag_extended = (flags & 0b0100000000000000) != 0
        assert not flag_extended
        flag_stage = flags & 0b0011000000000000
        name_length = flags & 0b0000111111111111

        idx += 62

        # 读取文件名
        if name_length < 0xFFF:
            assert content[idx + name_length] == 0x00
            raw_name = content[idx:idx+name_length]
            idx += name_length + 1
        else:
            null_idx = content.find(b'\x00', idx + 0xFFF)
            raw_name = content[idx:null_idx]
            idx = null_idx + 1

        name = raw_name.decode("utf8")

        # 8 字节对齐
        idx = 8 * ceil(idx / 8)

        entries.append(GitIndexEntry(
            ctime=(ctime_s, ctime_ns), mtime=(mtime_s, mtime_ns),
            dev=dev, ino=ino,
            mode_type=mode_type, mode_perms=mode_perms,
            uid=uid, gid=gid,
            fsize=fsize, sha=sha,
            flag_assume_valid=flag_assume_valid,
            flag_stage=flag_stage,
            name=name))

    return GitIndex(version=version, entries=entries)


def index_write(repo, index):
    """将索引写入文件"""
    with open(repo_file(repo, "index"), "wb") as f:
        # 写入头部
        f.write(b"DIRC")
        f.write(index.version.to_bytes(4, "big"))
        f.write(len(index.entries).to_bytes(4, "big"))

        idx = 0
        for e in index.entries:
            # 写入一个条目的所有字段
            f.write(e.ctime[0].to_bytes(4, "big"))
            f.write(e.ctime[1].to_bytes(4, "big"))
            f.write(e.mtime[0].to_bytes(4, "big"))
            f.write(e.mtime[1].to_bytes(4, "big"))
            f.write(e.dev.to_bytes(4, "big"))
            f.write(e.ino.to_bytes(4, "big"))

            mode = (e.mode_type << 12) | e.mode_perms
            f.write(mode.to_bytes(4, "big"))

            f.write(e.uid.to_bytes(4, "big"))
            f.write(e.gid.to_bytes(4, "big"))
            f.write(e.fsize.to_bytes(4, "big"))
            f.write(int(e.sha, 16).to_bytes(20, "big"))

            flag_assume_valid = 0x1 << 15 if e.flag_assume_valid else 0
            name_bytes = e.name.encode("utf8")
            name_length = min(len(name_bytes), 0xFFF)

            f.write((flag_assume_valid | e.flag_stage | name_length).to_bytes(2, "big"))
            f.write(name_bytes)
            f.write((0).to_bytes(1, "big"))

            idx += 62 + len(name_bytes) + 1

            # 填充到 8 字节对齐
            if idx % 8 != 0:
                pad = 8 - (idx % 8)
                f.write((0).to_bytes(pad, "big"))
                idx += pad

# ============================================================
# ls-files 命令  显示 Git 暂存区（index）中的所有文件
# ============================================================
argsp = argsubparsers.add_parser("ls-files", help="Show files in the index")
argsp.add_argument("--verbose", action="store_true", help="Show everything.")

def cmd_ls_files(args):
    repo = repo_find()
    index = index_read(repo)
    if args.verbose:
        print(f"Index file format v{index.version}, containing {len(index.entries)} entries.")

    for e in index.entries:
        print(e.name)
        if args.verbose:
            entry_type = { 0b1000: "regular file",
                           0b1010: "symlink",
                           0b1110: "git link" }[e.mode_type]
            print(f"  {entry_type} with perms: {e.mode_perms:o}")
            print(f"  on blob: {e.sha}")
            print(f"  created: {datetime.fromtimestamp(e.ctime[0])}.{e.ctime[1]}, modified: {datetime.fromtimestamp(e.mtime[0])}.{e.mtime[1]}")
            print(f"  device: {e.dev}, inode: {e.ino}")
            try:
                print(f"  user: {pwd.getpwuid(e.uid).pw_name} ({e.uid})  group: {grp.getgrgid(e.gid).gr_name} ({e.gid})")
            except NameError:
                # These modules are not available on Windows, so just use the less-nice info.
                print(f"  user: {e.uid}  group: {e.gid}")
            print(f"  flags: stage={e.flag_stage} assume_valid={e.flag_assume_valid}")

# ============================================================
# status 命令（显示工作区状态）
# ============================================================
argsp = argsubparsers.add_parser("status", help="Show the working tree status.")

def cmd_status(_):
    """status 命令入口"""
    repo = repo_find()
    index = index_read(repo)

    cmd_status_branch(repo)
    cmd_status_head_index(repo, index)
    print()
    cmd_status_index_worktree(repo, index)


def branch_get_active(repo):
    """获取当前活动分支的名称
    
    Returns:
        分支名，如果 HEAD 处于分离状态则返回 False
    """
    with open(repo_file(repo, "HEAD"), "r") as f:
        head = f.read()

    if head.startswith("ref: refs/heads/"):
        return head[16:-1]  # 去掉 "ref: refs/heads/" 和换行符
    else:
        return False  # 分离的 HEAD,不在分支上,直接指向一个 commit sha


def cmd_status_branch(repo):
    """显示当前分支信息"""
    branch = branch_get_active(repo)
    if branch:
        print(f"On branch {branch}.")
    else:
        print(f"HEAD detached at {object_find(repo, 'HEAD')}")


def tree_to_dict(repo, ref, prefix=""):
    """将 tree 对象转换为路径到 SHA-1 的映射
    
    Args:
        ref: tree 对象的引用
        prefix: 当前路径前缀
    
    Returns:
        {相对路径: SHA-1}
    """
    ret = dict()
    # 1. 获取 tree 对象
    tree_sha = object_find(repo, ref, fmt=b"tree")
    tree = object_read(repo, tree_sha)
    
    for leaf in tree.items:
        # 2. 拼接完整路径
        full_path = os.path.join(prefix, leaf.path)
        # 例如: prefix="src", leaf.path="main.c" → "src/main.c"
        
        # 3. 判断是否是子树（目录）
        is_subtree = leaf.mode.startswith(b'04')  # 040000 是目录
        
        if is_subtree:
            # 递归处理子 Tree
            ret.update(tree_to_dict(repo, leaf.sha, full_path)) # update() 将子字典的所有键值对合并到当前字典
        else:
            # 文件：直接记录路径 → SHA
            ret[full_path] = leaf.sha
    
    return ret


def cmd_status_head_index(repo, index):
    """比较 HEAD 和索引，显示待提交的变更"""
    print("Changes to be committed:")
    
    # 检查是否有任何提交
    try:
        # 尝试获取 HEAD 的 SHA
        head_sha = ref_resolve(repo, "HEAD")
        if head_sha is None:
            # 没有提交，显示所有文件为新增
            for entry in index.entries:
                print("  added:   ", entry.name)
            return
        
        # 尝试获取 tree
        head_commit = object_read(repo, head_sha)
        if head_commit is None or head_commit.fmt != b'commit':
            # 不是有效的 commit，显示所有文件为新增
            for entry in index.entries:
                print("  added:   ", entry.name)
            return
            
        head = tree_to_dict(repo, head_commit.kvlm[b'tree'].decode("ascii"))
    except Exception as e:
        # 出错时，显示所有文件为新增
        for entry in index.entries:
            print("  added:   ", entry.name)
        return
    
    # 有提交，正常比较
    for entry in index.entries:
        if entry.name in head:
            if head[entry.name] != entry.sha:
                print("  modified:", entry.name)
            del head[entry.name]
        else:
            print("  added:   ", entry.name)

    # 剩余在 HEAD 中的文件已被删除
    for entry in head.keys():
        print("  deleted: ", entry)


def cmd_status_index_worktree(repo, index):
    """比较索引和工作区，显示未暂存的变更"""
    print("Changes not staged for commit:")

    ignore = gitignore_read(repo)  # 读取 .gitignore
    gitdir_prefix = repo.gitdir + os.path.sep  # ".git/ " os.path.sep = "/" (Linux) 或 "\\" (Windows)

    # 收集工作区所有文件, os会自动递归遍历子目录
    all_files = list()
    # os.walk() 会遍历 worktree 下的所有目录和子目录，包括 .git 目录
    # 返回的 files 是当前目录下的文件名列表
    for (root, _, files) in os.walk(repo.worktree, True):
        # 跳过 .git 目录及其子目录（它们不属于工作区）
        if root == repo.gitdir or root.startswith(gitdir_prefix):
            continue
        # 将 os.walk() 找到的每个文件，转换为相对于仓库根目录的路径，并加入 all_files 列表
        for f in files:
            full_path = os.path.join(root, f)
            rel_path = os.path.relpath(full_path, repo.worktree)
            all_files.append(rel_path)

    # 比较索引中的文件与工作区
    for entry in index.entries:
        full_path = os.path.join(repo.worktree, entry.name)

        if not os.path.exists(full_path):
            print("  deleted: ", entry.name)
        else:
            stat = os.stat(full_path)
            ctime_ns = entry.ctime[0] * 10**9 + entry.ctime[1]
            mtime_ns = entry.mtime[0] * 10**9 + entry.mtime[1]
            
            # 如果元数据变化，需要比较内容
            if (stat.st_ctime_ns != ctime_ns) or (stat.st_mtime_ns != mtime_ns):
                with open(full_path, "rb") as fd:
                    new_sha = object_hash(fd, b"blob", None)
                    if entry.sha != new_sha:
                        print("  modified:", entry.name)

        if entry.name in all_files:
            all_files.remove(entry.name)

    # 显示未跟踪的文件
    print()
    print("Untracked files:")
    for f in all_files:
        if not check_ignore(ignore, f):
            print(" ", f)

# ============================================================
# .gitignore 处理
# ============================================================
def gitignore_parse1(raw):
    """解析一行 .gitignore 规则
    
    参数:
        raw: .gitignore 文件中的一行原始字符串（未经处理）
    
    返回:
        (pattern, accepted) 元组，或 None
        - pattern:  匹配模式（如 "*.pyc", "build/"）
        - accepted: True=忽略此文件, False=不忽略（排除规则）
        - None:     跳过这一行（空行或注释）
    """
    
    # 去除字符串首尾的空白字符（空格、制表符、换行符等）
    raw = raw.strip()

    # 情况1：空行 或 以 # 开头的注释行
    # 例如: "" 或 "# 这是注释"
    if not raw or raw[0] == "#":
        return None  # 跳过这一行，不参与匹配
    
    # 情况2：以 ! 开头的排除规则
    # 例如: "!test.pyc" → 表示 test.pyc 不被忽略
    elif raw[0] == "!":
        # raw[1:] 去掉开头的 !，返回模式 "test.pyc"
        # accepted=False 表示不忽略（排除规则）
        return (raw[1:], False)
    
    # 情况3：以 \ 开头的转义规则
    # 例如: "\#temp.txt" → # 被转义，表示字面意义的 #，不是注释
    elif raw[0] == "\\":
        # raw[1:] 去掉开头的 \，返回模式 "#temp.txt"
        # accepted=True 表示忽略
        return (raw[1:], True)
    
    # 情况4：普通规则（默认）
    # 例如: "*.pyc" 或 "build/" 或 "__pycache__/"
    else:
        # accepted=True 表示匹配的文件被忽略
        return (raw, True)


def gitignore_parse(lines):
    """解析多行 .gitignore 内容"""
    ret = list()
    for line in lines:
        parsed = gitignore_parse1(line)
        if parsed:
            ret.append(parsed)
    return ret


class GitIgnore:
    """忽略规则的集合"""
    def __init__(self, absolute, scoped):
        self.absolute = absolute  # 绝对路径规则（全局和本地 info/exclude）
        self.scoped = scoped      # 按作用域组织的规则（来自 .gitignore 文件）


def gitignore_read(repo):
    """读取所有忽略规则
    
    来源（优先级从低到高）：
    1. .git/info/exclude（仓库特定，不被版本控制）
    2. 全局配置 ~/.config/git/ignore
    3. 工作区中的 .gitignore 文件（被版本控制）
    """
    ret = GitIgnore(absolute=list(), scoped=dict())

    # 读取 .git/info/exclude
    repo_file_path = os.path.join(repo.gitdir, "info/exclude")
    if os.path.exists(repo_file_path):
        with open(repo_file_path, "r") as f:
            ret.absolute.append(gitignore_parse(f.readlines()))

    # 读取全局配置
    if "XDG_CONFIG_HOME" in os.environ:
        config_home = os.environ["XDG_CONFIG_HOME"]
    else:
        config_home = os.path.expanduser("~/.config")
    global_file = os.path.join(config_home, "git/ignore")
    if os.path.exists(global_file):
        with open(global_file, "r") as f:
            ret.absolute.append(gitignore_parse(f.readlines()))

    # 读取索引中的 .gitignore 文件
    index = index_read(repo)
    for entry in index.entries:
        if entry.name == ".gitignore" or entry.name.endswith("/.gitignore"):
            dir_name = os.path.dirname(entry.name)
            contents = object_read(repo, entry.sha)
            lines = contents.blobdata.decode("utf8").splitlines()
            ret.scoped[dir_name] = gitignore_parse(lines)

    return ret


def check_ignore1(rules, path):
    """检查单个规则集中是否有规则匹配路径
    
    Returns:
        匹配结果（True=包含，False=排除），无匹配返回 None
    """
    result = None
    # 遍历所有规则（后面的规则会覆盖前面的）
    for pattern, value in rules:
        # fnmatch 支持通配符：*, ?, [abc]
        # 例如 pattern="*.pyc", path="test.pyc" → 匹配
        if fnmatch(path, pattern):
            result = value  # 记录匹配结果，继续遍历（后面的规则可能覆盖）
    return result


def check_ignore_scoped(rules, path):
    """检查作用域规则（来自工作区的 .gitignore 文件）
    
    作用域规则按目录层级存储：
    - rules[""]: 根目录的 .gitignore
    - rules["src"]: src/.gitignore
    - rules["src/lib"]: src/lib/.gitignore
    
    参数:
        rules: 字典，键为目录路径，值为该目录的规则列表
        path:  要检查的文件路径
    
    返回:
        True  → 被忽略
        False → 不被忽略（排除规则）
        None  → 当前目录及父目录都没有匹配的规则
    """
    # 获取路径的父目录
    # 例如 path = "src/lib/main.c" → parent = "src/lib"
    parent = os.path.dirname(path)
    
    # 从当前文件的目录开始，向上逐级查找 .gitignore 规则
    while True:
        # 检查当前目录是否有 .gitignore 规则
        if parent in rules:
            # 在该目录的规则中查找匹配
            result = check_ignore1(rules[parent], path)
            if result is not None:
                return result  # 找到匹配，直接返回
        
        # 到达根目录（空字符串），停止查找
        if parent == "":
            break
        
        # 继续向上一级目录查找
        # "src/lib" → "src" → "" 
        parent = os.path.dirname(parent)
    
    return None  # 没有找到任何匹配

def check_ignore_absolute(rules, path):
    """检查绝对规则（.git/info/exclude 和全局配置）
    
    这些规则适用于整个仓库，没有目录层级的概念。
    后面的规则集优先级更高（覆盖前面的）。
    
    参数:
        rules: 规则集列表，每个元素是一个规则列表
              例如: [ [(".DS_Store", True)], [("*.log", True)] ]
        path:  要检查的文件路径
    
    返回:
        True  → 被忽略
        False → 不被忽略（默认）
    """
    # 遍历所有规则集（后面的优先级更高）
    for ruleset in rules:
        result = check_ignore1(ruleset, path)
        if result is not None:
            return result  # 返回匹配结果
    
    # 没有任何规则匹配，默认不忽略
    return False


def check_ignore(rules, path):
    """检查路径是否应被忽略（主函数）
    
    Git 忽略规则的优先级（从高到低）：
    1. 工作区中的 .gitignore（作用域规则，靠近文件的目录优先级更高）
    2. .git/info/exclude（仓库特定，不被版本控制）
    3. 全局配置 ~/.config/git/ignore
    
    参数:
        rules: GitIgnore 对象，包含 scoped 和 absolute 两个字段
        path:  要检查的文件路径（必须是相对于仓库根目录的路径）
    
    返回:
        True  → 路径应被忽略
        False → 路径不应被忽略
    
    异常:
        Exception: 如果路径是绝对路径（Git 要求使用相对路径）
    """
    # 检查路径必须是相对路径（保证可移植性）
    if os.path.isabs(path):
        raise Exception("Path must be relative to repository root")
    
    # 第一步：检查作用域规则（.gitignore 文件，优先级最高）
    # 从当前目录向上逐级查找，最近的 .gitignore 优先级最高
    result = check_ignore_scoped(rules.scoped, path)
    if result is not None:
        return result  # 找到匹配，直接返回
    
    # 第二步：检查绝对规则（info/exclude 和全局配置，优先级较低）
    return check_ignore_absolute(rules.absolute, path)


# ============================================================
# check-ignore 命令
# ============================================================

argsp = argsubparsers.add_parser("check-ignore", help="Check path(s) against ignore rules.")
argsp.add_argument("path", nargs="+", help="Paths to check")


def cmd_check_ignore(args):
    """check-ignore 命令：检查路径是否被 .gitignore 忽略"""
    
    # 1. 找到仓库
    repo = repo_find()
    
    # 2. 读取所有忽略规则
    rules = gitignore_read(repo)
    
    # 3. 检查每个路径，输出被忽略的
    for path in args.path:
        if check_ignore(rules, path):
            print(path)


# ============================================================
# add 命令（添加到暂存区）
# ============================================================

argsp = argsubparsers.add_parser("add", help="Add files contents to the index.")
argsp.add_argument("path", nargs="+", help="Files to add")


def cmd_add(args):
    """add 命令入口"""
    repo = repo_find()
    add(repo, args.path)


def add(repo, paths, delete=True, skip_missing=False):
    """将文件添加到暂存区
    
    参数:
        delete: 是否先从索引中删除这些路径（默认 True）
        skip_missing: 是否跳过缺失的文件（默认 False）
    
    为什么先删除？
        1. 处理已被删除的文件：如果文件之前被暂存过，但现在工作区已删除，
           再次 add 时应该从索引中移除该条目
            
        2. 处理重命名的文件：旧路径需要从索引中删除
            
        3. 保证索引与工作区同步：先删除再添加，确保索引中的条目是最新的
    """
    # 1. 先从索引中删除这些路径（如果存在）
    #    delete=False: 不从磁盘删除文件
    #    skip_missing=True: 忽略不存在的路径（不报错）
    rm(repo, paths, delete=False, skip_missing=True)
    #            ↑                    ↑
    #            |                    跳过不存在的文件
    #            只从索引删除，不删工作区文件

    worktree = repo.worktree + os.sep

    # 2. 收集合法的文件路径（绝对路径 + 相对路径）
    clean_paths = set()
    for path in paths:
        abspath = os.path.abspath(path)
        # 检查：必须在工作区内，且是文件（不是目录）
        if not (abspath.startswith(worktree) and os.path.isfile(abspath)):
            raise Exception(f"Not a file, or outside the worktree: {paths}")
        relpath = os.path.relpath(abspath, repo.worktree)
        clean_paths.add((abspath, relpath))

    # 3. 读取当前索引
    index = index_read(repo)

    # 4. 为每个文件创建索引条目
    for abspath, relpath in clean_paths:
        # 计算文件内容的 SHA（同时写入对象数据库）
        with open(abspath, "rb") as fd:
            sha = object_hash(fd, b"blob", repo)
            stat = os.stat(abspath)

            # 创建索引条目
            entry = GitIndexEntry(
                # 时间戳：秒 + 纳秒
                ctime=(int(stat.st_ctime), stat.st_ctime_ns % 10**9),
                mtime=(int(stat.st_mtime), stat.st_mtime_ns % 10**9),
                # 设备 ID 和 inode（取低32位，兼容Windows）
                dev = stat.st_dev & 0xFFFFFFFF,
                ino = stat.st_ino & 0xFFFFFFFF,
                # 文件类型：0b1000 = 普通文件
                mode_type=0b1000,
                # 权限：0644（rw-r--r--）
                mode_perms=0o644,
                # 用户ID和组ID（取低32位）
                uid=stat.st_uid & 0xFFFFFFFF,
                gid=stat.st_gid & 0xFFFFFFFF,
                # 文件大小（取低32位）
                fsize=stat.st_size & 0xFFFFFFFF,
                # 内容哈希
                sha=sha,
                # 标志位
                flag_assume_valid=False,
                flag_stage=False,  # 0 = 正常状态
                # 相对路径（相对于仓库根目录）
                name=relpath
            )
            index.entries.append(entry)

    # 5. 写回索引文件
    index_write(repo, index)


# ============================================================
# rm 命令（从暂存区和工作区删除）
# ============================================================
argsp = argsubparsers.add_parser("rm", help="Remove files from the working tree and the index.")
argsp.add_argument("path", nargs="+", help="Files to remove")

def cmd_rm(args):
    """rm 命令：从工作区和暂存区删除文件"""
    repo = repo_find()
    rm(repo, args.path)


def rm(repo, paths, delete=True, skip_missing=False):
    """从索引和工作区删除文件
    
    delete: True=删除磁盘文件, False=只删索引
    skip_missing: True=跳过不在索引中的文件
    """
    index = index_read(repo)
    worktree = repo.worktree + os.sep

    # 1. 规范化路径为绝对路径
    abspaths = set()
    for path in paths:
        abspath = os.path.abspath(path)
        if abspath.startswith(worktree):
            abspaths.add(abspath)
        else:
            raise Exception(f"Path outside worktree: {path}")

    # 2. 分离要保留和要删除的条目
    kept_entries = []
    remove_paths = []
    for e in index.entries:
        full_path = os.path.join(repo.worktree, e.name)
        if full_path in abspaths:
            remove_paths.append(full_path)
            abspaths.remove(full_path)
        else:
            kept_entries.append(e)

    # 3. 检查是否有文件不在索引中
    if abspaths and not skip_missing:
        raise Exception(f"Paths not in index: {abspaths}")

    # 4. 从磁盘删除文件
    if delete:
        for path in remove_paths:
            os.unlink(path)

    # 5. 更新索引
    index.entries = kept_entries
    index_write(repo, index)

# ============================================================
# commit 命令（创建提交）
# ============================================================

argsp = argsubparsers.add_parser("commit", help="Record changes to the repository.")
argsp.add_argument("-m", metavar="message", dest="message", help="Message to associate with this commit.")


def gitconfig_read():
    """读取 Git 全局配置
    
    读取两个位置的配置文件：
    1. XDG_CONFIG_HOME/git/config（通常是 ~/.config/git/config）
    2. ~/.gitconfig
    """
    # 确定 XDG 配置目录（默认 ~/.config）
    xdg_config_home = os.environ["XDG_CONFIG_HOME"] if "XDG_CONFIG_HOME" in os.environ else "~/.config"
    
    # 配置文件列表（按优先级从低到高）
    configfiles = [
        os.path.expanduser(os.path.join(xdg_config_home, "git/config")),
        os.path.expanduser("~/.gitconfig")
    ]
    
    config = configparser.ConfigParser()
    config.read(configfiles)  # 读取所有配置文件（后面的覆盖前面的）
    return config


def gitconfig_user_get(config):
    """从配置中获取用户信息（name <email> 格式）
    
    返回格式： "John Doe <john@example.com>"
    如果没有配置，返回 None
    """
    if "user" in config:
        if "name" in config["user"] and "email" in config["user"]:
            return f"{config['user']['name']} <{config['user']['email']}>"
    return None


def tree_from_index(repo, index):
    """从索引构建 tree 对象树
    
    这是 commit 的核心：将暂存区的扁平文件列表转换为 Git 的树形结构
    
    例如：
        索引中的文件：          构建的 Tree 结构：
        - src/main.c          root Tree
        - src/utils.h              └── src Tree
        - README.md                    ├── main.c
                                       └── utils.h
                              root Tree
                                  ├── README.md
                                  └── src Tree
    """
    # 1. 按目录组织条目
    contents = dict()
    contents[""] = list()  # 根目录

    for entry in index.entries:
        dirname = os.path.dirname(entry.name)  # 文件所在目录

        # 确保所有父目录都存在
        key = dirname
        while key != "":
            if key not in contents:
                contents[key] = list()
            key = os.path.dirname(key)  # 向上一级

        contents[dirname].append(entry)

    # 2. 按路径长度降序排序（先处理深层目录，后处理父目录）
    sorted_paths = sorted(contents.keys(), key=len, reverse=True)

    sha = None

    # 3. 从最深层的目录开始构建 tree
    for path in sorted_paths:
        tree = GitTree()

        for entry in contents[path]:
            if isinstance(entry, GitIndexEntry):
                # 普通文件：创建叶子节点
                # mode 格式：类型(2位) + 权限(4位)，如 "100644"
                leaf_mode = f"{entry.mode_type:02o}{entry.mode_perms:04o}".encode("ascii")
                leaf = GitTreeLeaf(
                    mode=leaf_mode, 
                    path=os.path.basename(entry.name),  # 只取文件名
                    sha=entry.sha
                )
            else:
                # 子目录：之前已创建的 tree，作为叶子
                leaf = GitTreeLeaf(mode=b"040000", path=entry[0], sha=entry[1])

            tree.items.append(leaf)

        # 将此 tree 写入对象数据库
        sha = object_write(tree, repo)

        # 将当前 tree 添加到父目录（作为子目录条目）
        parent = os.path.dirname(path)
        base = os.path.basename(path)
        contents[parent].append((base, sha))

    return sha


def commit_create(repo, tree, parent, author, timestamp, message):
    """创建 commit 对象
    
    参数：
        tree:      根 tree 的 SHA-1（目录快照）
        parent:    父 commit 的 SHA-1（首次提交为 None）
        author:    作者字符串，格式 "Name <email>"
        timestamp: datetime 对象（提交时间）
        message:   提交消息
    
    返回：
        commit 对象的 SHA-1
    """
    commit = GitCommit()
    
    # tree：目录快照
    commit.kvlm[b"tree"] = tree.encode("ascii")
    
    # parent：父提交（首次提交没有 parent）
    if parent:
        commit.kvlm[b"parent"] = parent.encode("ascii")

    # 清理提交消息（去除首尾空白，确保以换行结尾）
    message = message.strip() + "\n"

    # 格式化时区偏移（例如：+0800 或 -0500）
    offset = int(timestamp.astimezone().utcoffset().total_seconds())
    hours = offset // 3600
    minutes = (offset % 3600) // 60
    tz = "{}{:02}{:02}".format("+" if offset > 0 else "-", hours, minutes)

    # 格式：Name <email>  timestamp tz
    # 例如：John Doe <john@example.com> 1700000000 +0800
    author_str = author + " " + str(int(timestamp.timestamp())) + " " + tz

    commit.kvlm[b"author"] = author_str.encode("utf8")
    commit.kvlm[b"committer"] = author_str.encode("utf8")
    commit.kvlm[None] = message.encode("utf8")  # None 键表示提交消息

    return object_write(commit, repo)


def cmd_commit(args):
    """commit 命令入口
    
    流程：
        1. 读取索引（暂存区）
        2. 从索引构建 tree 对象
        3. 获取用户配置（name 和 email）
        4. 创建 commit 对象
        5. 更新当前分支的引用
    """
    repo = repo_find()
    index = index_read(repo)

    # 1. 从索引构建 tree（目录快照）
    tree = tree_from_index(repo, index)

    # 2. 获取用户信息（必须配置，否则 Git 会拒绝提交）
    user = gitconfig_user_get(gitconfig_read())
    if not user:
        print("Please set user.name and user.email in your Git configuration.")
        return

    # 3. 创建 commit 对象
    commit_sha = commit_create(
        repo,
        tree,
        object_find(repo, "HEAD"),  # 父提交（当前 HEAD 指向的 commit）
        user,
        datetime.now(),             # 提交时间
        args.message                # 提交消息
    )

    # 4. 更新当前分支的引用
    active_branch = branch_get_active(repo)
    if active_branch:
        # 正常状态：HEAD 指向分支，更新分支文件
        branch_path = os.path.join("refs/heads", active_branch)
        with open(repo_file(repo, branch_path), "w") as fd:
            fd.write(commit_sha + "\n")
    else:
        # 分离 HEAD 状态：HEAD 直接指向 commit
        with open(repo_file(repo, "HEAD"), "w") as fd:
            fd.write(commit_sha + "\n")