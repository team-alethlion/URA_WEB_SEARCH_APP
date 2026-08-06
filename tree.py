#!/usr/bin/env python3
"""
Project Structure Generator
Generates a visual tree of your project structure, excluding files and directories
typically ignored by .gitignore (node_modules, __pycache__, .env, etc.)
"""

import os
import sys
import fnmatch
from pathlib import Path

# Common patterns to exclude (similar to .gitignore)
EXCLUDED_PATTERNS = [
    # Python
    '__pycache__',
    '*.pyc',
    '*.pyo',
    '*.pyd',
    '.Python',
    '*.egg-info/',
    'dist/',
    'build/',
    'eggs/',
    '.eggs/',
    '*.egg',
    
    # Virtual Environment
    'venv/',
    'env/',
    '.env',
    '.venv',
    'ENV/',
    'env.bak/',
    'venv.bak/',
    
    # JavaScript/Node
    'node_modules/',
    'npm-debug.log*',
    'yarn-debug.log*',
    'yarn-error.log*',
    'package-lock.json',
    'yarn.lock',
    
    # React
    '.cache/',
    'public/build/',
    
    # IDEs and Editors
    '.vscode/',
    '.idea/',
    '*.swp',
    '*.swo',
    '*~',
    '.project',
    '.classpath',
    '.settings/',
    '*.sublime-project',
    '*.sublime-workspace',
    
    # OS Generated
    '.DS_Store',
    'Thumbs.db',
    'Desktop.ini',
    '.Spotlight-V100',
    '.Trashes',
    'ehthumbs.db',
    
    # Git
    '.git/',
    '.gitignore',
    '.gitattributes',
    '.gitmodules',
    '.ruff_cache/'
    
    # Testing and Coverage
    '.coverage',
    'htmlcov/',
    '.tox/',
    '.nox/',
    '.pytest_cache/',
    '.mypy_cache/',
    '.dmypy.json',
    'dmypy.json',
    
    # Logs and Databases
    '*.log',
    '*.sqlite',
    '*.sqlite3',
    '*.db',
    
    # Environment and Config
    '.env.local',
    '.env.development.local',
    '.env.test.local',
    '.env.production.local',
    '*.env',
    
    # Docker
    '.dockerignore',
    
    # Miscellaneous
    '.sass-cache/',
    '*.tmp',
    '*.temp',
    '.cache/',
    'tmp/',
    'temp/',
    '.hidden',
    '.logs/'

    # project
    '.hidden',
    'tree.py',
    'migrations',
    'staticfiles',
    'gonza-system-main/',
    # 'app'
]

# Patterns that should definitely be included (override exclusions)
INCLUDED_PATTERNS = [
    '.gitignore',
    '.env.example',
    '.env.sample',
]


class ProjectStructureGenerator:
    def __init__(self, root_path='.', output_file='project_structure.txt'):
        self.root_path = Path(root_path).resolve()
        self.output_file = output_file
        self.ignored = set()
        self.total_dirs = 0
        self.total_files = 0

    def should_ignore(self, path):
        """Check if a path matches any exclusion pattern"""
        path_str = str(path)
        path_name = path.name
        
        # Check if it's in the included patterns first
        for pattern in INCLUDED_PATTERNS:
            if fnmatch.fnmatch(path_name, pattern):
                return False
        
        # Check against excluded patterns
        for pattern in EXCLUDED_PATTERNS:
            if pattern.endswith('/'):
                # Directory pattern
                if path.is_dir() and fnmatch.fnmatch(path_name, pattern[:-1]):
                    return True
            else:
                # File or directory pattern
                if fnmatch.fnmatch(path_name, pattern):
                    return True
                # Check full path for patterns like *.egg-info/
                if fnmatch.fnmatch(path_str, f'*{pattern}*'):
                    return True
        
        # Ignore hidden files/directories (starting with .)
        if path_name.startswith('.') and path_name not in ['.gitignore', '.env.example', '.env.sample']:
            return True
            
        return False

    def generate_tree(self, directory, prefix=''):
        """Recursively generate the directory tree structure"""
        if self.should_ignore(directory):
            self.ignored.add(directory.name)
            return []
        
        tree_lines = []
        try:
            contents = sorted(directory.iterdir())
        except PermissionError:
            tree_lines.append(f"{prefix}[Permission Denied]")
            return tree_lines
        
        # Filter out ignored items
        items = [item for item in contents if not self.should_ignore(item)]
        
        # Separate directories and files
        dirs = [item for item in items if item.is_dir()]
        files = [item for item in items if item.is_file()]
        
        # Sort alphabetically (case-insensitive)
        dirs.sort(key=lambda x: x.name.lower())
        files.sort(key=lambda x: x.name.lower())
        
        # Combine with directories first
        all_items = dirs + files
        
        for i, item in enumerate(all_items):
            is_last = (i == len(all_items) - 1)
            
            if is_last:
                current_prefix = '└── '
                next_prefix = '    '
            else:
                current_prefix = '├── '
                next_prefix = '│   '
            
            # Determine icon/emoji based on file type
            icon = self.get_file_icon(item)
            
            if item.is_dir():
                self.total_dirs += 1
                tree_lines.append(f"{prefix}{current_prefix}{icon} {item.name}/")
                tree_lines.extend(self.generate_tree(item, prefix + next_prefix))
            else:
                self.total_files += 1
                # Add file size for context
                try:
                    size = item.stat().st_size
                    size_str = self.format_size(size)
                    tree_lines.append(f"{prefix}{current_prefix}{icon} {item.name} ({size_str})")
                except:
                    tree_lines.append(f"{prefix}{current_prefix}{icon} {item.name}")
        
        return tree_lines

    def get_file_icon(self, path):
        """Return an emoji icon based on file type"""
        if path.is_dir():
            return '📁'
        
        ext = path.suffix.lower()
        
        icons = {
            '.py': '🐍',
            '.js': '📜',
            '.jsx': '⚛️',
            '.ts': '📘',
            '.tsx': '⚛️',
            '.html': '🌐',
            '.css': '🎨',
            '.scss': '🎨',
            '.json': '📊',
            '.md': '📝',
            '.txt': '📄',
            '.yml': '⚙️',
            '.yaml': '⚙️',
            '.xml': '📋',
            '.csv': '📊',
            '.sql': '💾',
            '.sh': '💻',
            '.bat': '💻',
            '.env': '🔑',
            '.gitignore': '🚫',
            '.dockerignore': '🐳',
            'Dockerfile': '🐳',
            '.png': '🖼️',
            '.jpg': '🖼️',
            '.jpeg': '🖼️',
            '.gif': '🖼️',
            '.svg': '🖼️',
            '.ico': '🎯',
            '.pdf': '📕',
            '.zip': '📦',
            '.tar': '📦',
            '.gz': '📦',
            '.mp3': '🎵',
            '.mp4': '🎬',
            '.wav': '🎵',
            '.lock': '🔒',
        }
        
        return icons.get(ext, '📄')

    def format_size(self, size):
        """Format file size in human-readable format"""
        for unit in ['B', 'KB', 'MB', 'GB']:
            if size < 1024.0:
                return f"{size:.1f} {unit}" if unit != 'B' else f"{size} B"
            size /= 1024.0
        return f"{size:.1f} TB"

    def generate(self):
        """Generate the complete project structure"""
        if not self.root_path.exists():
            print(f"Error: Path '{self.root_path}' does not exist!")
            sys.exit(1)
        
        print(f"Generating project structure for: {self.root_path}")
        print("Excluding patterns similar to .gitignore...")
        
        # Generate the tree
        root_name = self.root_path.name or str(self.root_path)
        tree_lines = [f"📦 {root_name}/"]
        tree_lines.extend(self.generate_tree(self.root_path))
        
        # Add statistics
        tree_lines.append("")
        tree_lines.append("=" * 50)
        tree_lines.append(f"📊 Project Structure Summary")
        tree_lines.append("=" * 50)
        tree_lines.append(f"📁 Directories: {self.total_dirs}")
        tree_lines.append(f"📄 Files: {self.total_files}")
        if self.ignored:
            tree_lines.append(f"🚫 Ignored items: {len(self.ignored)}")
        
        # Write to file
        output = '\n'.join(tree_lines)
        
        with open(self.output_file, 'w', encoding='utf-8') as f:
            f.write(output)
        
        print(f"\n✅ Project structure saved to: {self.output_file}")
        print(f"📊 Found {self.total_dirs} directories and {self.total_files} files")
        print(f"🚫 Ignored {len(self.ignored)} items")
        
        # Also print to console
        print("\n" + output)

    def generate_simple(self):
        """Generate a simpler version without emojis and file sizes"""
        if not self.root_path.exists():
            print(f"Error: Path '{self.root_path}' does not exist!")
            sys.exit(1)
        
        tree_lines = [f"{self.root_path.name}/"]
        
        def simple_tree(directory, prefix=''):
            contents = sorted([item for item in directory.iterdir() 
                             if not self.should_ignore(item)])
            
            for i, item in enumerate(contents):
                is_last = (i == len(contents) - 1)
                current_prefix = '└── ' if is_last else '├── '
                next_prefix = '    ' if is_last else '│   '
                
                if item.is_dir():
                    tree_lines.append(f"{prefix}{current_prefix}{item.name}/")
                    simple_tree(item, prefix + next_prefix)
                else:
                    tree_lines.append(f"{prefix}{current_prefix}{item.name}")
        
        simple_tree(self.root_path)
        
        output = '\n'.join(tree_lines)
        
        with open(self.output_file, 'w', encoding='utf-8') as f:
            f.write(output)
        
        print(f"\nSimple project structure saved to: {self.output_file}")
        print("\n" + output)


def main():
    """Main entry point"""
    import argparse
    
    parser = argparse.ArgumentParser(
        description='Generate project structure similar to tree command, respecting .gitignore patterns'
    )
    parser.add_argument(
        'path',
        nargs='?',
        default='.',
        help='Root path of the project (default: current directory)'
    )
    parser.add_argument(
        '-o', '--output',
        default='project_structure.txt',
        help='Output file name (default: project_structure.txt)'
    )
    parser.add_argument(
        '-s', '--simple',
        action='store_true',
        help='Generate simple structure without emojis and file sizes'
    )
    
    args = parser.parse_args()
    
    generator = ProjectStructureGenerator(args.path, args.output)
    
    if args.simple:
        generator.generate_simple()
    else:
        generator.generate()


if __name__ == '__main__':
    main()