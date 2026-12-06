/* Native Win32 WGL 3.3 core backend. Same trusted desktop GLSL, no bundled driver.
 * Offscreen framebuffer avoids clipping at the physical screen resolution.
 * Exit 78 denotes missing WGL 3.3 support; shader/render failures stay errors.
 */
#ifndef SKELL_RENDERER_WGL_H
#define SKELL_RENDERER_WGL_H
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <io.h>
#include <fcntl.h>
#include <wchar.h>

#define SKELL_GL_FUNCTIONS(X) \
 X(GLuint,glCreateShader,(GLenum)) \
 X(GLuint,glCreateProgram,(void)) \
 X(void,glShaderSource,(GLuint,GLsizei,const char *const*,const GLint*)) \
 X(void,glCompileShader,(GLuint)) \
 X(void,glGetShaderiv,(GLuint,GLenum,GLint*)) \
 X(void,glGetShaderInfoLog,(GLuint,GLsizei,GLsizei*,char*)) \
 X(void,glAttachShader,(GLuint,GLuint)) \
 X(void,glLinkProgram,(GLuint)) \
 X(void,glGetProgramiv,(GLuint,GLenum,GLint*)) \
 X(void,glGetProgramInfoLog,(GLuint,GLsizei,GLsizei*,char*)) \
 X(void,glUseProgram,(GLuint)) \
 X(void,glGenVertexArrays,(GLsizei,GLuint*)) \
 X(void,glBindVertexArray,(GLuint)) \
 X(void,glViewport,(GLint,GLint,GLsizei,GLsizei)) \
 X(void,glUniform2f,(GLint,float,float)) \
 X(void,glUniform1f,(GLint,float)) \
 X(void,glUniform1i,(GLint,GLint)) \
 X(void,glUniform4fv,(GLint,GLsizei,const float*)) \
 X(void,glUniform3f,(GLint,float,float,float)) \
 X(void,glDrawArrays,(GLenum,GLint,GLsizei)) \
 X(void,glPixelStorei,(GLenum,GLint)) \
 X(void,glReadPixels,(GLint,GLint,GLsizei,GLsizei,GLenum,GLenum,void*)) \
 X(void,glDeleteProgram,(GLuint)) \
 X(void,glDeleteShader,(GLuint)) \
 X(void,glDeleteVertexArrays,(GLsizei,const GLuint*)) \
 X(GLint,glGetUniformLocation,(GLuint,const char*)) \
 X(const GLubyte *,glGetString,(GLenum)) \
 X(GLenum,glGetError,(void)) \
 X(void,glGenFramebuffers,(GLsizei,GLuint*)) \
 X(void,glBindFramebuffer,(GLenum,GLuint)) \
 X(void,glGenRenderbuffers,(GLsizei,GLuint*)) \
 X(void,glBindRenderbuffer,(GLenum,GLuint)) \
 X(void,glRenderbufferStorage,(GLenum,GLenum,GLsizei,GLsizei)) \
 X(void,glFramebufferRenderbuffer,(GLenum,GLenum,GLenum,GLuint)) \
 X(GLenum,glCheckFramebufferStatus,(GLenum)) \
 X(void,glDeleteFramebuffers,(GLsizei,const GLuint*)) \
 X(void,glDeleteRenderbuffers,(GLsizei,const GLuint*)) 

#define GL_DECLARE(ret,name,args) typedef ret (APIENTRY *name##_fn) args; static name##_fn name;
SKELL_GL_FUNCTIONS(GL_DECLARE)
#undef GL_DECLARE

static HWND scene_window;
static HDC scene_dc;
static HGLRC scene_context,scene_bootstrap;
static GLuint scene_fbo,scene_color;
static const wchar_t scene_class[]=L"SkellMotionSceneWGL";

static PROC resolve_gl(const char *name){
    PROC p=wglGetProcAddress(name);
    if(!p||(uintptr_t)p<=3u||(uintptr_t)p==UINTPTR_MAX)
        p=GetProcAddress(GetModuleHandleW(L"opengl32.dll"),name);
    return p;
}
static int wgl_unavailable(const char *reason){
    fprintf(stderr,"SKELL_WGL_UNAVAILABLE: %s (install an OpenGL 3.3-capable vendor driver)\n",reason);
    return 0;
}
static int scene_wgl_start(int width,int height){
    HINSTANCE instance=GetModuleHandleW(NULL);
    WNDCLASSW wc={0};wc.style=CS_OWNDC;wc.lpfnWndProc=DefWindowProcW;
    wc.hInstance=instance;wc.lpszClassName=scene_class;
    if(!RegisterClassW(&wc)&&GetLastError()!=ERROR_CLASS_ALREADY_EXISTS)return wgl_unavailable("window class");
    scene_window=CreateWindowExW(0,scene_class,L"",WS_POPUP,0,0,1,1,NULL,NULL,instance,NULL);
    if(!scene_window)return wgl_unavailable("hidden window");
    scene_dc=GetDC(scene_window);
    if(!scene_dc)return wgl_unavailable("device context");
    PIXELFORMATDESCRIPTOR pfd={0};
    pfd.nSize=(WORD)sizeof(pfd);pfd.nVersion=1;
    pfd.dwFlags=PFD_DRAW_TO_WINDOW|PFD_SUPPORT_OPENGL;
    pfd.iPixelType=PFD_TYPE_RGBA;pfd.cColorBits=24;pfd.iLayerType=PFD_MAIN_PLANE;
    int pixel=ChoosePixelFormat(scene_dc,&pfd);
    if(!pixel||!SetPixelFormat(scene_dc,pixel,&pfd))return wgl_unavailable("pixel format");
    scene_bootstrap=wglCreateContext(scene_dc);
    if(!scene_bootstrap||!wglMakeCurrent(scene_dc,scene_bootstrap))return wgl_unavailable("legacy context");
    typedef HGLRC (WINAPI *create_context_fn)(HDC,HGLRC,const int*);
    create_context_fn create_context=NULL;
    PROC proc=resolve_gl("wglCreateContextAttribsARB");
    if(!proc)return wgl_unavailable("core profile extension");
    memcpy(&create_context,&proc,sizeof(create_context));
    const int attrs[]={0x2091,3,0x2092,3,0x9126,1,0};
    scene_context=create_context(scene_dc,NULL,attrs);
    if(!scene_context||!wglMakeCurrent(scene_dc,scene_context))return wgl_unavailable("OpenGL 3.3 core context");
    wglDeleteContext(scene_bootstrap);scene_bootstrap=NULL;
#define GL_LOAD(ret,name,args) do{PROC p=resolve_gl(#name);if(!p)return wgl_unavailable(#name);memcpy(&name,&p,sizeof(name));}while(0);
    SKELL_GL_FUNCTIONS(GL_LOAD)
#undef GL_LOAD
    glGenFramebuffers(1,&scene_fbo);
    glBindFramebuffer(0x8D40,scene_fbo);
    glGenRenderbuffers(1,&scene_color);
    glBindRenderbuffer(0x8D41,scene_color);
    glRenderbufferStorage(0x8D41,0x8051,width,height);
    glFramebufferRenderbuffer(0x8D40,0x8CE0,0x8D41,scene_color);
    if(!scene_fbo||!scene_color||glCheckFramebufferStatus(0x8D40)!=0x8CD5||glGetError()){
        fputs("Cannot allocate offscreen OpenGL framebuffer\n",stderr);return -1;
    }
    return 1;
}
static void scene_wgl_stop(void){
    if(scene_fbo)glDeleteFramebuffers(1,&scene_fbo);
    if(scene_color)glDeleteRenderbuffers(1,&scene_color);
    wglMakeCurrent(NULL,NULL);
    if(scene_context)wglDeleteContext(scene_context);
    if(scene_bootstrap)wglDeleteContext(scene_bootstrap);
    if(scene_dc&&scene_window)ReleaseDC(scene_window,scene_dc);
    if(scene_window)DestroyWindow(scene_window);
    UnregisterClassW(scene_class,GetModuleHandleW(NULL));
}
#endif
