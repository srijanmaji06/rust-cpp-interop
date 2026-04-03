import json
import os
import clang.cindex

class ASTExtractor:
    def __init__(self, filename):
        self.filename = os.path.abspath(filename)
        # We need to initialize the index
        self.index = clang.cindex.Index.create()
        self.tu = self.index.parse(self.filename, args=['-x', 'c++', '-std=c++17'])

    def extract(self):
        classes = []
        for node in self.tu.cursor.walk_preorder():
            # Only process nodes from the main file, avoid system headers
            if node.location.file is not None and node.location.file.name == self.filename:
                if node.kind == clang.cindex.CursorKind.CLASS_DECL:
                    class_data = self._parse_class(node)
                    if class_data:
                        classes.append(class_data)
        
        return {
            "file": os.path.basename(self.filename),
            "classes": classes
        }

    def _parse_class(self, node):
        class_name = node.spelling
        if not class_name:
            return None
        
        methods = []
        for child in node.get_children():
            if child.access_specifier == clang.cindex.AccessSpecifier.PUBLIC:
                if child.kind in (clang.cindex.CursorKind.CXX_METHOD, clang.cindex.CursorKind.CONSTRUCTOR):
                    method_name = child.spelling
                    
                    # Instead of relying on libclang's incomplete type deduction without stdlib
                    # We capture the exact tokens that make up the signature
                    tokens = list(child.get_tokens())
                    signature_tokens = []
                    for t in tokens:
                        if t.spelling == '{':  # Ignore inline bodies if any
                            break
                        signature_tokens.append(t.spelling)
                    
                    # Reconstruct signature roughly
                    signature = " ".join(signature_tokens)
                    
                    methods.append({
                        "name": method_name,
                        "is_constructor": child.kind == clang.cindex.CursorKind.CONSTRUCTOR,
                        "signature": signature
                    })
        
        return {
            "name": class_name,
            "methods": methods
        }

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        extractor = ASTExtractor(sys.argv[1])
        print(json.dumps(extractor.extract(), indent=2))
