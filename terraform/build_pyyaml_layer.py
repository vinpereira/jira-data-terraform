#!/usr/bin/env python3
"""
Script to create Lambda layer with PyYAML package
Run: python3 build_pyyaml_layer.py
"""

import os
import subprocess
import zipfile
import shutil
import tempfile
import sys
import hashlib

def create_pyyaml_layer():
    """Create Lambda layer with PyYAML"""
    
    print("🛠️ PyYAML Layer Builder")
    print("=" * 50)
    
    layer_zip_path = "lambda_layers/pyyaml_layer.zip"
    
    # Check if layer already exists and is valid
    if os.path.exists(layer_zip_path):
        file_size = os.path.getsize(layer_zip_path)
        if file_size > 100 * 1024:  # > 100KB
            print(f"✅ Layer already exists ({file_size / 1024:.1f} KB)")
            print("   Skipping rebuild. Delete the file to rebuild.")
            return True
        else:
            print(f"🔄 Existing layer is too small ({file_size} bytes), rebuilding...")
    
    print("📦 Creating new PyYAML layer...")
    
    # Create lambda_layers directory
    os.makedirs("lambda_layers", exist_ok=True)
    
    # Use temporary directory
    with tempfile.TemporaryDirectory() as temp_dir:
        print(f"   🗂️ Using temporary directory: {temp_dir}")
        
        # Create layer structure: python/lib/python3.11/site-packages/
        layer_structure = os.path.join(temp_dir, "python", "lib", "python3.11", "site-packages")
        os.makedirs(layer_structure, exist_ok=True)
        
        # Install PyYAML
        print("   ⬇️ Installing PyYAML==6.0.1...")
        try:
            subprocess.run([
                sys.executable, '-m', 'pip', 'install',
                'PyYAML==6.0.1',
                '--target', layer_structure,
                '--no-deps',
                '--no-cache-dir',
                '--quiet'
            ], check=True)
        except subprocess.CalledProcessError as e:
            print(f"   ❌ Error installing PyYAML: {e}")
            return False
        
        # Cleanup unnecessary files
        print("   🧹 Cleaning up...")
        cleanup_patterns = ['*.dist-info', '*.pyc', '*.pyo', '__pycache__']
        files_removed = 0
        
        for root, dirs, files in os.walk(layer_structure):
            # Remove __pycache__ directories
            if '__pycache__' in dirs:
                shutil.rmtree(os.path.join(root, '__pycache__'))
                files_removed += 1
            
            # Remove .pyc and .pyo files
            for file in files:
                if file.endswith(('.pyc', '.pyo')):
                    os.remove(os.path.join(root, file))
                    files_removed += 1
            
            # Remove .dist-info directories
            for dir_name in dirs[:]:
                if dir_name.endswith('.dist-info'):
                    shutil.rmtree(os.path.join(root, dir_name))
                    files_removed += 1
                    dirs.remove(dir_name)
        
        print(f"   🗑️ {files_removed} unnecessary files/dirs removed")
        
        # Create ZIP
        print("   📦 Creating ZIP file...")
        with zipfile.ZipFile(layer_zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            for root, dirs, files in os.walk(temp_dir):
                for file in files:
                    file_path = os.path.join(root, file)
                    arcname = os.path.relpath(file_path, temp_dir)
                    zf.write(file_path, arcname)
        
        # Get final size and hash
        file_size = os.path.getsize(layer_zip_path)
        with open(layer_zip_path, 'rb') as f:
            file_hash = hashlib.sha256(f.read()).hexdigest()[:16]
        
        print(f"\n✅ Layer created successfully!")
        print(f"   📁 Location: {layer_zip_path}")
        print(f"   📊 Size: {file_size / 1024:.1f} KB")
        print(f"   🔐 Hash: {file_hash}")
        
        return True

if __name__ == "__main__":
    try:
        success = create_pyyaml_layer()
        if success:
            print("\n🎉 PyYAML layer ready to use!")
            sys.exit(0)
        else:
            print("\n❌ PyYAML layer creation failed.")
            sys.exit(1)
    except KeyboardInterrupt:
        print("\n🔄 Process interrupted.")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)