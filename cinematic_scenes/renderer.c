/* Optional Linux EGL / Windows WGL OpenGL renderer for trusted bundled GLSL templates.
 * Six native float32 values per frame on stdin; tightly packed top-down RGB24 on stdout.
 * EGL and GL ABI declarations keep the offline build independent of development headers.
 * Only the standard EGL 1.5 and desktop GL entry points below are used. */
#include <errno.h>
#include <limits.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef void *EGLDisplay, *EGLConfig, *EGLSurface, *EGLContext;
typedef unsigned int EGLBoolean, EGLenum, GLenum, GLuint, GLbitfield;
typedef int EGLint, GLint, GLsizei;
typedef intptr_t EGLAttrib;
typedef unsigned char GLubyte;
#ifdef _WIN32
#include "renderer-wgl.h"
#else
extern EGLDisplay eglGetPlatformDisplay(EGLenum,void*,const EGLAttrib*);
extern EGLBoolean eglInitialize(EGLDisplay,EGLint*,EGLint*),eglBindAPI(EGLenum),eglChooseConfig(EGLDisplay,const EGLint*,EGLConfig*,EGLint,EGLint*),eglMakeCurrent(EGLDisplay,EGLSurface,EGLSurface,EGLContext),eglDestroySurface(EGLDisplay,EGLSurface),eglDestroyContext(EGLDisplay,EGLContext),eglTerminate(EGLDisplay);
extern EGLSurface eglCreatePbufferSurface(EGLDisplay,EGLConfig,const EGLint*);
extern EGLContext eglCreateContext(EGLDisplay,EGLConfig,EGLContext,const EGLint*);
extern EGLint eglGetError(void);
extern GLuint glCreateShader(GLenum),glCreateProgram(void);
extern void glShaderSource(GLuint,GLsizei,const char *const*,const GLint*),glCompileShader(GLuint),glGetShaderiv(GLuint,GLenum,GLint*),glGetShaderInfoLog(GLuint,GLsizei,GLsizei*,char*),glAttachShader(GLuint,GLuint),glLinkProgram(GLuint),glGetProgramiv(GLuint,GLenum,GLint*),glGetProgramInfoLog(GLuint,GLsizei,GLsizei*,char*),glUseProgram(GLuint),glGenVertexArrays(GLsizei,GLuint*),glBindVertexArray(GLuint),glViewport(GLint,GLint,GLsizei,GLsizei),glUniform2f(GLint,float,float),glUniform1f(GLint,float),glUniform3f(GLint,float,float,float),glDrawArrays(GLenum,GLint,GLsizei),glPixelStorei(GLenum,GLint),glReadPixels(GLint,GLint,GLsizei,GLsizei,GLenum,GLenum,void*),glDeleteProgram(GLuint),glDeleteShader(GLuint),glDeleteVertexArrays(GLsizei,const GLuint*);
extern void glUniform1i(GLint,GLint),glUniform4fv(GLint,GLsizei,const float*);
extern GLint glGetUniformLocation(GLuint,const char*);
extern const GLubyte *glGetString(GLenum);
extern GLenum glGetError(void);
#endif
enum { EGL_PLATFORM_SURFACELESS_MESA=0x31DD,EGL_OPENGL_API=0x30A2,EGL_SURFACE_TYPE=0x3033,EGL_PBUFFER_BIT=1,EGL_RENDERABLE_TYPE=0x3040,EGL_OPENGL_BIT=8,EGL_RED_SIZE=0x3024,EGL_GREEN_SIZE=0x3023,EGL_BLUE_SIZE=0x3022,EGL_NONE=0x3038,EGL_WIDTH=0x3057,EGL_HEIGHT=0x3056,EGL_CONTEXT_MAJOR_VERSION=0x3098,EGL_CONTEXT_MINOR_VERSION=0x30FB,EGL_CONTEXT_OPENGL_PROFILE_MASK=0x30FD,EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT=1,GL_VERTEX_SHADER=0x8B31,GL_FRAGMENT_SHADER=0x8B30,GL_COMPILE_STATUS=0x8B81,GL_LINK_STATUS=0x8B82,GL_RENDERER=0x1F01,GL_VERSION=0x1F02,GL_PACK_ALIGNMENT=0x0D05,GL_TRIANGLES=4,GL_RGB=0x1907,GL_UNSIGNED_BYTE=0x1401 };
#ifdef _WIN32
typedef wchar_t argchar;
#define ARG_MAIN wmain
#define ARG_COMPARE wcscmp
#define ARG_PROBE L"--probe"
#define ARG_STREAM_PROBE L"--stream-probe"
#define ARG_STREAM L"stream-v1"
#define ARG_STAGE L"stage-v1"
#define ARG_STAGE_PROBE L"--stage-probe"
#define ARG_STRTOL wcstol
#define ARG_OPEN(path) _wfopen(path,L"rb")
#else
typedef char argchar;
#define ARG_MAIN main
#define ARG_COMPARE strcmp
#define ARG_PROBE "--probe"
#define ARG_STREAM_PROBE "--stream-probe"
#define ARG_STREAM "stream-v1"
#define ARG_STAGE "stage-v1"
#define ARG_STAGE_PROBE "--stage-probe"
#define ARG_STRTOL strtol
#define ARG_OPEN(path) fopen(path,"rb")
#endif
static int integer(const argchar *s,int lo,int hi,int *out){argchar *end;errno=0;long n=ARG_STRTOL(s,&end,10);if(errno||!*s||*end||n<lo||n>hi)return 0;*out=(int)n;return 1;}
static char *load(const argchar *path){FILE *f=ARG_OPEN(path);if(!f)return NULL;char *s=NULL;if(fseek(f,0,SEEK_END)==0){long n=ftell(f);if(n>0&&n<=262144&&fseek(f,0,SEEK_SET)==0){s=calloc((size_t)n+1,1);if(s&&fread(s,1,(size_t)n,f)!=(size_t)n){free(s);s=NULL;}}}fclose(f);return s;}
static GLuint compile(GLenum type,const char *source){GLuint s=glCreateShader(type);GLint ok=0;if(!s)return 0;glShaderSource(s,1,&source,NULL);glCompileShader(s);glGetShaderiv(s,GL_COMPILE_STATUS,&ok);if(!ok){char log[4096]={0};glGetShaderInfoLog(s,sizeof(log)-1,NULL,log);fprintf(stderr,"Shader compile: %s\n",log);glDeleteShader(s);return 0;}return s;}
int ARG_MAIN(int argc,argchar **argv){
 int w=16,h=16,n=1,rc=1; char *src=NULL;unsigned char *buf=NULL;GLuint p=0,vs=0,fs=0,vao=0;int current=0;_Static_assert(sizeof(float)==4,"32-bit float required");
#ifdef _WIN32
 if(_setmode(_fileno(stdin),_O_BINARY)<0||_setmode(_fileno(stdout),_O_BINARY)<0){fputs("Cannot set binary frame streams\n",stderr);return 1;}
#else
 EGLDisplay d=NULL;EGLSurface surface=NULL;EGLContext context=NULL;
#endif
 if(argc==2&&ARG_COMPARE(argv[1],ARG_STREAM_PROBE)==0){fputs("SKELL_STREAM_V1\n",stdout);return fflush(stdout)==EOF?1:0;}
 if(argc==2&&ARG_COMPARE(argv[1],ARG_STAGE_PROBE)==0){fputs("SKELL_STAGE_V1\n",stdout);return fflush(stdout)==EOF?1:0;}
 int stage=argc==6&&ARG_COMPARE(argv[5],ARG_STAGE)==0;
 int streaming=argc==6&&ARG_COMPARE(argv[5],ARG_STREAM)==0;
 int probe=argc==2&&ARG_COMPARE(argv[1],ARG_PROBE)==0;
 if(!probe&&(argc!=6||!integer(argv[2],16,3840,&w)||!integer(argv[3],16,2160,&h)||!integer(argv[4],1,1800,&n)||w%2||h%2)){fputs("Invalid renderer clock/dimensions\n",stderr);return 1;}
 if(!probe&&!(src=load(argv[1]))){fputs("Cannot load shader\n",stderr);goto end;}
#ifdef _WIN32
 int platform=scene_wgl_start(w,h);
 if(platform<=0){rc=platform==0?78:1;goto end;}current=1;
#else
 d=eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS_MESA,NULL,NULL);EGLint major,minor,count=0;EGLConfig cfg=NULL;
 if(!d||!eglInitialize(d,&major,&minor)||!eglBindAPI(EGL_OPENGL_API)){fprintf(stderr,"EGL initialize %x\n",eglGetError());goto end;}
 const EGLint config[]={EGL_SURFACE_TYPE,EGL_PBUFFER_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_BIT,EGL_RED_SIZE,8,EGL_GREEN_SIZE,8,EGL_BLUE_SIZE,8,EGL_NONE};
 const EGLint dims[]={EGL_WIDTH,w,EGL_HEIGHT,h,EGL_NONE};const EGLint attrs[]={EGL_CONTEXT_MAJOR_VERSION,3,EGL_CONTEXT_MINOR_VERSION,3,EGL_CONTEXT_OPENGL_PROFILE_MASK,EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT,EGL_NONE};
 if(!eglChooseConfig(d,config,&cfg,1,&count)||count<1){fputs("No OpenGL pbuffer config\n",stderr);goto end;}
 surface=eglCreatePbufferSurface(d,cfg,dims);context=eglCreateContext(d,cfg,NULL,attrs);
 if(!surface||!context||!eglMakeCurrent(d,surface,surface,context)){fprintf(stderr,"EGL context %x\n",eglGetError());goto end;}current=1;
#endif
 fprintf(stderr,"Renderer %s; GL %s\n",(const char*)glGetString(GL_RENDERER),(const char*)glGetString(GL_VERSION));
 if(probe){rc=0;goto end;}
 vs=compile(GL_VERTEX_SHADER,"#version 330 core\nvoid main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(p*2.-1.,0.,1.);}");fs=compile(GL_FRAGMENT_SHADER,src);if(!vs||!fs)goto end;
 p=glCreateProgram();glAttachShader(p,vs);glAttachShader(p,fs);glLinkProgram(p);GLint linked=0;glGetProgramiv(p,GL_LINK_STATUS,&linked);if(!linked){char log[4096]={0};glGetProgramInfoLog(p,sizeof(log)-1,NULL,log);fprintf(stderr,"Program link: %s\n",log);goto end;}
 glUseProgram(p);glGenVertexArrays(1,&vao);glBindVertexArray(vao);glViewport(0,0,w,h);glPixelStorei(GL_PACK_ALIGNMENT,1);
 GLint res=glGetUniformLocation(p,"res"),cam=glGetUniformLocation(p,"cam"),mode=glGetUniformLocation(p,"mode"),mech=glGetUniformLocation(p,"mechanism"),light=glGetUniformLocation(p,"lighting");glUniform2f(res,(float)w,(float)h);
 GLint su[11];
 if(stage){const char *names[]={"uRes","uEye","uTarget","uLight","uFov","uPower","uAmbient","uCount","uPos[0]","uMat[0]","uShape[0]"};for(int j=0;j<11;j++){su[j]=glGetUniformLocation(p,names[j]);if(su[j]<0){fputs("Stage shader uniform mismatch\n",stderr);goto end;}}glUniform2f(su[0],(float)w,(float)h);}
 size_t stride=(size_t)w*3;buf=malloc(stride*(size_t)h);if(!buf)goto end;
 for(int i=0;i<n;i++){float v[109];size_t values=stage?109u:6u;size_t bytes=values*sizeof(float);size_t got=fread(v,1,bytes,stdin);if(streaming&&got==0&&feof(stdin)&&!ferror(stdin)){rc=0;goto end;}if(got!=bytes){fputs("Truncated animation payload\n",stderr);goto end;}for(size_t j=0;j<values;j++)if(!isfinite(v[j])){fputs("Nonfinite animation value\n",stderr);goto end;}if(stage){if(v[12]<1.f||v[12]>8.f||(float)(int)v[12]!=v[12]){fputs("Invalid stage object count\n",stderr);goto end;}glUniform3f(su[1],v[0],v[1],v[2]);glUniform3f(su[2],v[3],v[4],v[5]);glUniform3f(su[3],v[6],v[7],v[8]);glUniform1f(su[4],v[9]);glUniform1f(su[5],v[10]);glUniform1f(su[6],v[11]);glUniform1i(su[7],(GLint)v[12]);glUniform4fv(su[8],8,v+13);glUniform4fv(su[9],8,v+45);glUniform4fv(su[10],8,v+77);}else{glUniform1f(cam,v[0]);glUniform1f(mode,v[1]);glUniform1f(mech,v[2]);glUniform3f(light,v[3],v[4],v[5]);}glDrawArrays(GL_TRIANGLES,0,3);glReadPixels(0,0,w,h,GL_RGB,GL_UNSIGNED_BYTE,buf);GLenum err=glGetError();if(err){fprintf(stderr,"OpenGL error %x at frame %d\n",err,i);goto end;}for(int y=h-1;y>=0;y--)if(fwrite(buf+(size_t)y*stride,1,stride,stdout)!=stride){fputs("Raw frame output failed\n",stderr);goto end;}if(streaming&&fflush(stdout)==EOF){fputs("Raw frame flush failed\n",stderr);goto end;}fprintf(stderr,"SKELL_FRAME %d/%d\n",i+1,n);fflush(stderr);}
 if(fgetc(stdin)!=EOF||ferror(stdin)||fflush(stdout)==EOF){fputs("Animation payload/output mismatch\n",stderr);goto end;}rc=0;
 end: if(current){if(vao)glDeleteVertexArrays(1,&vao);if(p)glDeleteProgram(p);if(vs)glDeleteShader(vs);if(fs)glDeleteShader(fs);}
#ifdef _WIN32
 scene_wgl_stop();
#else
 if(current)eglMakeCurrent(d,NULL,NULL,NULL);
 if(context)eglDestroyContext(d,context);
 if(surface)eglDestroySurface(d,surface);
 if(d)eglTerminate(d);
#endif
 free(src);free(buf);return rc;
}
